"""Few-shot "learn from examples" on CLIP image embeddings (numpy only).

score_by_examples(E, pos, neg) -> per-image score (higher = more like the examples)
  - fewer than MIN_LR positives: cosine similarity to the centred mean of the examples
  - otherwise: class-balanced, L2-regularised logistic regression (IRLS) on the embeddings
"""
import numpy as np

MIN_LR = 3
N_RANDOM_NEG = 800


def _sigmoid(x):
    return 1.0 / (1.0 + np.exp(-np.clip(x, -30, 30)))


def _fit_logreg(Z, y, sw, l2=3.0, iters=15):
    n, d = Z.shape
    Za = np.hstack([Z, np.ones((n, 1), dtype=Z.dtype)]).astype(np.float64)
    reg = np.r_[np.full(d, l2), 0.0]
    w = np.zeros(d + 1)
    for _ in range(iters):
        p = _sigmoid(Za @ w)
        g = Za.T @ (sw * (p - y)) + reg * w
        s = sw * p * (1 - p) + 1e-6
        H = Za.T @ (Za * s[:, None]) + np.diag(reg + 1e-6)
        step = np.linalg.solve(H, g)
        w -= step
        if np.abs(step).max() < 1e-4:
            break
    return w[:-1], w[-1]


def score_by_examples(E, valid, pos, neg_explicit=(), seed=0):
    """E: (N, D) unit-norm embeddings. valid: bool mask of rows that have an embedding.
    pos / neg_explicit: index lists. Returns (scores[N], mode)."""
    pos = [i for i in pos if valid[i]]
    if not pos:
        raise ValueError("no positive examples")
    neg_explicit = [i for i in neg_explicit if valid[i]]
    mu = E[valid].mean(0)
    sd = float(E[valid].std()) + 1e-6
    Z = (E - mu) / sd

    if len(pos) < MIN_LR:
        proto = Z[pos].mean(0)
        proto /= np.linalg.norm(proto) + 1e-9
        Zn = Z / (np.linalg.norm(Z, axis=1, keepdims=True) + 1e-9)
        return Zn @ proto, "similarity"

    rng = np.random.default_rng(seed)
    taken = set(pos) | set(neg_explicit)
    pool = np.array([i for i in np.where(valid)[0] if i not in taken])
    k = min(len(pool), N_RANDOM_NEG)
    neg_rand = rng.choice(pool, k, replace=False) if k else np.array([], dtype=int)
    neg = np.r_[neg_rand, np.array(neg_explicit, dtype=int)].astype(int)

    X = Z[np.r_[np.array(pos, dtype=int), neg]]
    y = np.r_[np.ones(len(pos)), np.zeros(len(neg))]
    sw = np.where(y == 1, 0.5 / len(pos), 0.5 / len(neg)) * len(y)
    sw[len(pos) + len(neg_rand):] *= 3.0     # explicit "not this" marks count more
    w, b = _fit_logreg(X, y, sw)
    return Z @ w + b, "classifier"
