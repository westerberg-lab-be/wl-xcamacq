"""Where the head is and where it points, as `docs/contracts/head-fit.md` states it: the reference, and the judge that
`include/xspectator/head_fit.hpp` is held to.

`HeadFit(calibration, shape, settings, table).fit(keypoints, status)` gives one set's `message.Head`.

It takes the same sum of squares, the same limits and the same reasons as C++, and finds its answer its own way: the six
numbers themselves are what it moves, from many more starts, all at once, until nothing moves any more, however many rounds that
takes; the error comes from the whole covariance of what was seen. It keeps nothing from one set to the next. Plain and
slow on purpose: a judge, never in a session.
"""

from __future__ import annotations

import itertools
import math

import numpy as np

from wl_xspectator.calibration import Calibration
from wl_xspectator.headshape import LEAST_POINTS, Shape, rotation
from wl_xspectator.message import MAX_KEYPOINTS, SLOTS, Head, State, Status, Table, Why
from wl_xspectator.signalsref import MOST_ROUNDS, PULLS_LESS, HeadSettings

# The same limits as C++'s (head_fit.hpp, where each has its reason).
LEFT_OUT_ONE_IN = 3
MOST_NOD_DEG = 75.0
TURNED_AWAY = -0.2
REACH = 2.0

FACES = ("face_left", "face_right", "face_front")
#: The reason of a slot that was not measured; one not due is no reason.
WHY_OF = {Status.NO_FRAME: Why.CAMERA, Status.CAMERA_LOST: Why.CAMERA, Status.LAMP_WRONG: Why.LAMP,
          Status.NO_MODEL: Why.MODEL, Status.BLOCKED: Why.BLOCKED}

_STARTS = np.array(list(itertools.product(range(-180, 180, 30), (-45, 0, 45))), float)  # turn, nod
_ROUNDS = 400
_SETTLED = 1e-6  # of the head's own errors
_X, _Y, _Z = (np.array(m, float) for m in ([[0, 0, 0], [0, 0, -1], [0, 1, 0]], [[0, 0, 1], [0, 0, 0], [-1, 0, 0]],
                                           [[0, -1, 0], [1, 0, 0], [0, 0, 0]]))  # d/d angle of a turn about each axis, at 0


class HeadFitError(ValueError):
    """Settings, a shape, a calibration and a table that do not go together. `key` names what is wrong."""

    def __init__(self, text: str, key: str):
        super().__init__(text)
        self.key = key


def _fail(key: str, why: str):
    raise HeadFitError(f"{key}: {why}", key)


def _about(axis: np.ndarray, angle: np.ndarray) -> np.ndarray:
    """The rotations about an axis by (k,) angles, radians."""
    return np.eye(3) + np.sin(angle)[:, None, None] * axis + (1 - np.cos(angle))[:, None, None] * (axis @ axis)


def _turned(poses: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """R = Ry(turn) Rx(-nod) Rz(tilt) of (k, 6) poses, and its derivatives by each angle, a degree: (k, 3, 3, 3)."""
    turn, nod, tilt = np.radians(poses[:, 3:]).T
    a, b, c = _about(_Y, turn), _about(_X, -nod), _about(_Z, tilt)
    by = np.stack([_Y @ a @ b @ c, -(a @ _X @ b @ c), a @ b @ _Z @ c], axis=1)
    return a @ b @ c, np.radians(by)


def angles(R: np.ndarray) -> np.ndarray:
    """Turn, nod, tilt of a rotation, degrees: the nod from -90 to 90."""
    return np.degrees([math.atan2(R[0, 2], R[2, 2]), math.asin(min(1.0, max(-1.0, R[1, 2]))), math.atan2(R[1, 0], R[1, 1])])


class _Ends:
    """Where a number of starts came to: poses (k, 6), the spots each kept (k, n), and what all spots say against it."""

    def __init__(self, poses, kept, cost, settled, usable):
        self.poses, self.kept, self.cost, self.settled, self.usable = poses, kept, cost, settled, usable

    def __add__(self, other: _Ends) -> _Ends:
        return _Ends(*(np.concatenate([getattr(self, k), getattr(other, k)])
                       for k in ("poses", "kept", "cost", "settled", "usable")))


class HeadFit:
    def __init__(self, calibration: Calibration | None, shape: Shape | None, settings: HeadSettings | None, table: Table):
        """Refused by name: a setting out of its range, a table that names another calibration, shape or camera, and face
        cameras whose keypoints hold fewer than `points_least` of the shape's points."""
        if settings is not None:
            s = settings
            for key, good, why in (("likelihood_floor", 0 <= s.likelihood_floor <= 1, "is not from 0 to 1"),
                                   ("point_px", 0 < s.point_px < math.inf, "is not above 0"),
                                   ("points_least", LEAST_POINTS <= s.points_least <= MAX_KEYPOINTS, "is not from 4 to 36"),
                                   ("far_off", PULLS_LESS < s.far_off < math.inf, "is not above 2"),
                                   ("rounds_most", 1 <= s.rounds_most <= MOST_ROUNDS, "is not from 1 to 1000")):
                if not good:
                    _fail(f"head.{key}", why)
        for key, named, here in (("calibration", table.head.calibration, calibration.id if calibration else ""),
                                 ("shape", table.head.shape, shape.label if shape else "")):
            if named != here:
                _fail(f"head.{key}", f"in the message's table is '{named}', not '{here}'")
        self.settings = settings
        self.flags = 1 if shape is not None and shape.provisional else 0
        self.keypoints = sum(len(c.keypoints) for c in table.cameras)
        self.missing = Why.NOT_CALIBRATED if calibration is None else Why.NOT_SET if shape is None or settings is None else None
        if self.missing is not None:
            return
        self.cameras = calibration.cameras
        self.places = shape.places()
        self.frame_mm, self.frame_deg = calibration.place_error_mm, calibration.direction_error_deg
        self.zero_mm, self.zero_deg = shape.zero_error_mm, shape.zero_error_deg
        self.error_mm = np.array([p.error_mm for p in shape.points])
        self.faces = [k for k, c in enumerate(calibration.cameras) if c.role in FACES]
        self.sources, start = [], 0  # (slot, keypoint among all, point of the shape)
        for k, (entry, camera) in enumerate(zip(table.cameras, calibration.cameras, strict=True)):
            if entry.role != camera.role:
                _fail(f"cameras[{k}].role", f"in the message's table is '{entry.role}', not '{camera.role}'")
            if k in self.faces:
                self.sources += [(k, start + i, shape.names.index(name)) for i, name in enumerate(entry.keypoints)
                                 if name in shape.names]
            start += len(entry.keypoints)
        known = {p for _, _, p in self.sources}
        if len(known) < settings.points_least:
            unknown = ", ".join(name for p, name in enumerate(shape.names) if p not in known)
            _fail("head.points_least", f"is {settings.points_least}, but the face cameras' models know only {len(known)} of "
                                       f"the shape's points; none knows {unknown}")

    # ---- One set ----

    def fit(self, keypoints, status) -> Head:
        """The head of one set. `keypoints` are every camera's (x, y, likelihood) in table order; `status` each slot's."""

        def none(why: Why) -> Head:
            return Head(why=why, flags=self.flags)

        if self.missing is not None:
            return none(self.missing)
        keypoints = np.asarray(keypoints, np.float32).astype(float)
        if keypoints.shape != (self.keypoints, 3):
            return none(Why.MODEL)
        states = [Status(int(status[k])) for k in self.faces]
        if Status.MEASURED not in states:
            return none(min((WHY_OF[s] for s in states if s in WHY_OF), default=Why.CAMERA))
        rows = [(slot, p, *keypoints[i, :2]) for slot, i, p in self.sources
                if status[slot] == Status.MEASURED and np.isfinite(keypoints[i]).all()
                and keypoints[i, 2] >= self.settings.likelihood_floor]
        if not rows:
            return none(Why.LIKELIHOOD)
        seen = np.array(rows)
        self.slot, self.point, self.pixel = seen[:, 0].astype(int), seen[:, 1].astype(int), seen[:, 2:]
        every = np.ones((1, len(seen)), bool)
        if not self._enough(every)[0]:
            return none(Why.LIKELIHOOD)
        found = self._found()
        if found is None:
            return none(Why.LIKELIHOOD)
        pose, error, noise, kept = found
        cameras = sum(1 << k for k in set(self.slot[kept]))
        total = np.sqrt(error**2 + self._fixed(pose))
        return Head(State.OFF, Why.NONE, self.flags, int(cameras), int(kept.sum()), int((~kept).sum()), tuple(pose[:3]),
                    tuple(total[:3]), tuple(error[:3]), tuple(noise[:3]), tuple(pose[3:]), tuple(total[3:]), tuple(error[3:]), tuple(noise[3:]))

    def _fixed(self, pose: np.ndarray) -> np.ndarray:
        """The squares of what is the same in every set: what small turns and shifts of the frame, and of the head on its own
        zero, by their stated errors, do to the six numbers, each tried by itself."""
        R, at, small = rotation(*pose[3:]), pose[:3], 1e-6
        moved = [np.concatenate([e, np.zeros(3)]) for e in np.diag(self.frame_mm)]
        moved += [np.concatenate([self.zero_mm * e, np.zeros(3)]) for e in R.T]
        for sd, axis in zip(self.frame_deg, (_X, _Y, _Z)):
            turn = _about(axis, np.array([small]))[0]
            moved.append(math.radians(sd) / small * np.concatenate([turn @ at - at, angles(turn @ R) - pose[3:]]))
        for sd, axis in zip(self.zero_deg, (_Y, _X, _Z)):  # turn, nod and tilt
            turn = _about(axis, np.array([small]))[0]
            moved.append(np.concatenate([np.zeros(3), math.radians(sd) / small * (angles(R @ turn) - pose[3:])]))
        return (np.array(moved) ** 2).sum(axis=0)

    def _found(self):
        """The pose, its errors, the noise in them and the spots it rests on, or None where no one head can be told."""
        rays = [self.cameras[k].direction(*pixel) for k, pixel in zip(self.slot, self.pixel)]
        self.centers = np.array([self.cameras[k].center() for k in self.slot])
        self.rays = np.array([np.zeros(3) if d is None else d for d in rays])
        starts = [self._placed(rotation(turn, nod, 0)) for turn, nod in _STARTS]
        ends = self._follow(np.array([s for s in starts if s is not None]).reshape(-1, 6))
        if not ends.usable.any():
            return None
        best = self._best(ends)
        ends += self._follow(self._mirrored(ends.poses[best], ends.kept[best]))
        best = self._best(ends)
        kept = ends.kept[best]
        doubts = [kept & (np.arange(len(kept)) != i) for i in np.flatnonzero(kept)]
        doubts += [kept & (self.slot != k) for k in np.unique(self.slot[kept])]
        doubts = np.array([d for d in doubts if self._points(d[None])[0] >= LEAST_POINTS]).reshape(-1, len(kept))
        if len(doubts):
            ends += self._doubt(np.repeat(ends.poses[best][None], len(doubts), axis=0), doubts)

        best = self._best(ends)
        _, _, misfit = self._errors(ends.poses[best], ends.kept[best])
        most = ends.cost[best] + (self.settings.far_off * max(1.0, misfit)) ** 2
        alike = np.array([self._plain(p) for p in ends.poses[ends.cost <= most]])
        for e in np.argsort(ends.cost, kind="stable"):
            if not ends.usable[e] or ends.cost[e] > most:
                continue
            pose, (errors, noise, _) = self._plain(ends.poses[e]), self._errors(ends.poses[e], ends.kept[e])
            off = alike - pose
            off[:, 3:] = (off[:, 3:] + 180) % 360 - 180
            if (np.abs(off) <= REACH * errors).all():
                if abs(pose[4]) > MOST_NOD_DEG or self._from_behind(pose, ends.kept[e]):
                    return None
                return pose, errors, noise, ends.kept[e]
        return None

    @staticmethod
    def _best(ends: _Ends) -> int:
        return int(np.argmin(np.where(ends.usable, ends.cost, np.inf)))

    @staticmethod
    def _plain(pose: np.ndarray) -> np.ndarray:
        """The same head with its angles in their usual range."""
        return np.concatenate([pose[:3], angles(rotation(*pose[3:]))])

    def _points(self, kept: np.ndarray) -> np.ndarray:
        """How many different points of the shape each row keeps."""
        there = np.zeros((len(kept), len(self.places)), bool)
        for p in range(len(self.places)):
            there[:, p] = kept[:, self.point == p].any(axis=1)
        return there.sum(axis=1)

    def _enough(self, kept: np.ndarray) -> np.ndarray:
        good = self._points(kept) >= self.settings.points_least
        good &= (~kept).sum(axis=1) * LEFT_OUT_ONE_IN <= kept.shape[1]
        for k in np.unique(self.slot):
            here = self.slot == k
            good &= (~kept[:, here]).sum(axis=1) * 2 <= here.sum()
        return good

    # ---- Starts ----

    def _placed(self, R: np.ndarray) -> np.ndarray | None:
        """The pose with this rotation whose points lie nearest to the lines they are seen on."""
        lined = self.rays.any(axis=1)
        across = np.eye(3) - self.rays[lined, :, None] * self.rays[lined, None, :]
        to = self.centers[lined] - self.places[self.point[lined]] @ R.T
        t, _, rank, _ = np.linalg.lstsq(across.reshape(-1, 3), np.einsum("nij,nj->ni", across, to).ravel(), rcond=1e-6)
        return np.concatenate([t, angles(R)]) if rank == 3 else None

    def _mirrored(self, pose: np.ndarray, kept: np.ndarray) -> np.ndarray:
        """For each camera, the pose it would take for this one: the points, nearly flat, tipped the other way against its
        line of sight."""
        R, own = rotation(*pose[3:]), self.places[self.point[kept]]
        middle = own.mean(axis=0)
        flat = np.linalg.svd(own - middle)[2][2]
        out = []
        for k in np.unique(self.slot[kept]):
            sight = R @ middle + pose[:3] - self.cameras[k].center()
            sight /= np.linalg.norm(sight)
            out.append(self._placed((np.eye(3) - 2 * np.outer(sight, sight)) @ R @ (np.eye(3) - 2 * np.outer(flat, flat))))
        return np.array([p for p in out if p is not None]).reshape(-1, 6)

    def _from_behind(self, pose: np.ndarray, kept: np.ndarray) -> bool:
        R, own = rotation(*pose[3:]), self.places[self.point[kept]]
        middle = np.array([0, 0, -np.linalg.norm(self.places, axis=1).max() / 2])
        out, to = (own - middle) @ R.T, self.centers[kept] - (own @ R.T + pose[:3])
        cosine = (out * to).sum(axis=1) / np.linalg.norm(out, axis=1) / np.linalg.norm(to, axis=1)
        return (cosine < TURNED_AWAY).sum() * LEFT_OUT_ONE_IN > kept.sum()

    # ---- The least squares, many starts at once ----

    def _look(self, poses: np.ndarray):
        """What each pose leaves of every spot, px (k, n, 2); each spot's error, px; and the pixel's derivatives by the
        point's place and by the six numbers. NaN where a camera cannot see the point there."""
        R, by_angle = _turned(poses)
        own = self.places[self.point]
        places = np.einsum("kij,nj->kni", R, own) + poses[:, None, :3]
        k, n = places.shape[:2]
        off, by = np.empty((k, n, 2)), np.empty((k, n, 2, 3))
        for slot in np.unique(self.slot):
            here = self.slot == slot
            pixels, slopes = self.cameras[slot].sees_all(places[:, here].reshape(-1, 3))
            off[:, here] = self.pixel[here] - pixels.reshape(k, -1, 2)
            by[:, here] = slopes.reshape(k, -1, 2, 3)
        px_per_mm2 = (by**2).sum(axis=(2, 3)) / 2
        sigma = np.sqrt(self.settings.point_px**2 + self.error_mm[self.point] ** 2 * px_per_mm2)
        moves = np.einsum("kaij,nj->knia", by_angle, own)
        return off, sigma, by, np.concatenate([by, by @ moves], axis=3)

    @staticmethod
    def _cost(off, sigma, kept, pulls):
        far = np.linalg.norm(off, axis=2) / sigma
        near = np.minimum(far, pulls[:, None])
        with np.errstate(invalid="ignore"):
            each = np.where(kept, near * (2 * far - near), 0.0)
        return np.where(np.isnan(each).any(axis=1), np.inf, each.sum(axis=1))

    def _settle(self, poses, kept, pulls):
        """Moves each pose to the least sum near it. Gives the poses and which of them settled there."""
        poses, settled, damped = poses.copy(), np.zeros(len(poses), bool), np.full(len(poses), 1e-3)
        going = np.ones(len(poses), bool)
        for _ in range(_ROUNDS):
            at = np.flatnonzero(going)
            if not len(at):
                break
            off, sigma, _, by = self._look(poses[at])
            cost = self._cost(off, sigma, kept[at], pulls[at])
            lost = ~np.isfinite(cost)
            going[at[lost]] = False
            at, off, sigma, by, cost = at[~lost], off[~lost], sigma[~lost], by[~lost], cost[~lost]
            far = np.linalg.norm(off, axis=2) / sigma
            root = np.where(kept[at], np.sqrt(np.minimum(1.0, pulls[at][:, None] / np.maximum(far, 1e-300))), 0.0) / sigma
            left = np.nan_to_num(off * root[..., None]).reshape(len(at), -1)
            slope = np.nan_to_num(by * root[..., None, None]).reshape(len(at), -1, 6)
            normal, toward = np.swapaxes(slope, 1, 2) @ slope, np.einsum("kij,ki->kj", slope, left)
            size = np.sqrt(np.maximum(np.einsum("kii->ki", normal), 1e-300))
            normal, toward = normal / size[:, :, None] / size[:, None, :], toward / size
            held = np.linalg.eigvalsh(normal)[:, 0] > 1e-12
            step = np.zeros_like(toward)
            step[held] = np.linalg.solve(normal[held], toward[held][..., None])[..., 0]
            done = held & ((step * toward).sum(axis=1) <= _SETTLED**2)
            poses[at[done]] += (step / size)[done]
            settled[at[done]], going[at[done]] = True, False
            damp = normal + damped[at][:, None, None] * np.eye(6)
            tried = poses[at] + np.linalg.solve(damp, toward[..., None])[..., 0] / size
            after = self._cost(self._look(tried)[0], sigma, kept[at], pulls[at])
            better = ~done & (after <= cost * (1 + 1e-13))
            poses[at[better]] = tried[better]
            damped[at] = np.where(better, damped[at] / 10, np.maximum(damped[at] * 10, 1e-9))
            going[at[damped[at] > 1e12]] = False
        return poses, settled

    def _far(self, poses):
        off, sigma, *_ = self._look(poses)
        return np.nan_to_num(np.linalg.norm(off, axis=2) / sigma, nan=np.inf)

    def _closed(self, poses, kept, settled) -> _Ends:
        far = np.minimum(self._far(poses), self.settings.far_off)
        return _Ends(poses, kept, (far**2).sum(axis=1), settled, settled & self._enough(kept))

    def _follow(self, poses) -> _Ends:
        """From each start: first far-off spots pull less, then all alike; the farthest is left out, one at a time."""
        k, n = len(poses), len(self.slot)
        kept, pulls = np.ones((k, n), bool), np.full(k, PULLS_LESS)
        settled, going = np.zeros(k, bool), np.ones(k, bool)
        while going.any():
            at = np.flatnonzero(going)
            enough = self._enough(kept[at])
            settled[at], going[at[~enough]] = False, False
            at = at[enough]
            if not len(at):
                break
            poses[at], settled[at] = self._settle(poses[at], kept[at], pulls[at])
            going[at[~settled[at]]] = False
            far = np.where(kept[at], self._far(poses[at]), 0.0)
            for i, k_ in enumerate(at):
                worst = int(np.argmax(far[i]))
                if not settled[k_]:
                    continue
                if far[i, worst] > self.settings.far_off:
                    kept[k_, worst] = False
                elif pulls[k_] < np.inf:
                    pulls[k_] = np.inf
                else:
                    going[k_] = False
        return self._closed(poses, kept, settled)

    def _doubt(self, poses, kept) -> _Ends:
        """From a head found, without some of its spots: every spot in or out by what that says of it, until the same ones
        stay in."""
        k = len(poses)
        kept, settled, going, plain = kept.copy(), np.zeros(k, bool), np.ones(k, bool), np.full(k, np.inf)
        for _ in range(_ROUNDS):
            at = np.flatnonzero(going)
            if not len(at):
                break
            few = self._points(kept[at]) < LEAST_POINTS
            settled[at], going[at[few]] = False, False
            at = at[~few]
            if not len(at):
                break
            poses[at], settled[at] = self._settle(poses[at], kept[at], plain[at])
            near = self._far(poses[at]) <= self.settings.far_off
            same = (near == kept[at]).all(axis=1)
            going[at[same | ~settled[at]]] = False
            on = ~same & settled[at]
            kept[at[on]] = near[on]
        return self._closed(poses, kept, settled & ~going)

    def _errors(self, pose, kept) -> tuple[np.ndarray, np.ndarray, float]:
        """One standard deviation of each of the six numbers, times the misfit where that is above 1; the noise, the part of it that is
        new in each set, which leaves the shape's errors out; and the misfit."""
        off, sigma, by_place, by = (v[0][kept] for v in self._look(self._plain(pose)[None]))
        n, point = len(off), self.point[kept]
        weight = np.repeat(1 / sigma**2, 2)
        slope = by.reshape(-1, 6)
        # What was seen moves the six numbers by `moves`; how it varies together: each spot's own px, and one shape error
        # for each point, whichever cameras see it.
        size = np.sqrt((slope**2 * weight[:, None]).sum(axis=0))
        toward = (slope / size * weight[:, None]).T
        moves = np.linalg.solve(toward @ (slope / size), toward) / size[:, None]
        own = self.settings.point_px**2 * np.eye(2 * n)
        together = own.copy()
        for p in np.unique(point):
            shared = np.where((np.repeat(point, 2) == p)[:, None], by_place.reshape(-1, 3), 0.0) * self.error_mm[p]
            together += shared @ shared.T
        misfit = math.sqrt(float(((off / sigma[:, None]) ** 2).sum()) / (2 * n - 6))
        errors, noise = (np.sqrt(np.diag(moves @ of @ moves.T)) * max(1.0, misfit) for of in (together, own))
        return np.maximum(errors, noise), noise, misfit  # equal without shape errors, but for the last digit
