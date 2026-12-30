"""Exposure planning for artist-supplied transition drawings."""
import numpy as np


def exposures(poses, count):
    """Distribute the available frames by motion, including the seam back to key 1."""
    if not 2 <= len(poses) <= min(count, 12):
        raise ValueError("Choose 2–12 drawings and at least one frame per drawing.")
    samples = np.stack([np.asarray(p.convert("RGBa").resize((64, 64)), dtype=np.float32)
                        for p in poses])
    delta = abs(samples - np.roll(samples, -1, axis=0))
    # A moving grip or eyelid is small relative to the entire silhouette.
    face = delta[:, 21:39, 15:50].mean((1,2,3))
    grip = delta[:, 36:58, 8:56].mean((1,2,3))
    distance = delta.mean((1,2,3)) + .42*grip + .25*face
    weights = np.power(distance+1.0, .73)
    weights = np.minimum(weights, 2.4*weights.mean())
    minimum = max(1, min(3, count//len(poses)))
    extra = count - minimum*len(poses)
    cumulative = np.r_[0, weights.astype(float).cumsum()]
    lengths = minimum + np.diff(np.rint(extra*cumulative/cumulative[-1]).astype(int))
    return lengths


def timeline(poses, count):
    lengths = exposures(poses, count)
    for i,n in enumerate(lengths):
        # Keep passing poses moving, avoiding a full stop on each breakdown.
        a = 1.5*n/(n+lengths[i-1])
        b = 1.5*n/(n+lengths[(i+1)%len(lengths)])
        for j in range(n):
            u = j/n
            yield i, float(u*u*(3-2*u)+u*(1-u)*(a*(1-u)-b*u))
