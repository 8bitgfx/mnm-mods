"""Small trainings for the doctor's selftest: each planted bug must be found, and each sound one must be left alone."""
import json, sys, time

import torch
import torch.nn as nn
import torch.nn.functional as F
from torch.utils.data import DataLoader, TensorDataset


def blobs(seed, n=512, d=20, classes=5, noise=1.0):
    g = torch.Generator().manual_seed(100 + seed)
    y = torch.randint(0, classes, (n,), generator=g)
    centers = torch.randn(classes, d, generator=torch.Generator().manual_seed(5)) * 1.5
    x = centers[y] + noise * torch.randn(n, d, generator=g)
    return x / x.std(), y


def loader(x, y, shuffle=True, size=32):
    return DataLoader(TensorDataset(x, y), batch_size=size, shuffle=shuffle)


def mlp(d=20, classes=5, act=nn.ReLU, depth=2, width=64, end=()):
    layers, w = [], d
    for _ in range(depth):
        layers += [nn.Linear(w, width), act()]
        w = width
    return nn.Sequential(*layers, nn.Linear(w, classes), *end)


def kit(model, data, device, lr=1e-3, **more):
    model = model.to(device)
    return {"model": model, "optimizer": torch.optim.Adam([p for p in model.parameters() if p.requires_grad], lr=lr), "train": data, "loss": lambda m, b: F.cross_entropy(m(b[0]), b[1]), "forward": lambda m, b: m(b[0]), "labels": lambda b: b[1], "task": "classify", **more}


class Conv(nn.Module):
    def __init__(self):
        super().__init__()
        self.net = nn.Sequential(nn.Conv2d(3, 16, 3, padding=1), nn.BatchNorm2d(16), nn.ReLU(), nn.MaxPool2d(2), nn.Conv2d(16, 32, 3, padding=1), nn.BatchNorm2d(32), nn.ReLU(), nn.AdaptiveAvgPool2d(1), nn.Flatten(), nn.Dropout(0.1), nn.Linear(32, 5))

    def forward(self, x):
        return self.net(x)


class Tiny(nn.Module):
    """A one-layer language model, with or without its causal mask."""

    def __init__(self, causal=True, vocab=30, d=48):
        super().__init__()
        self.causal, self.emb, self.pos = causal, nn.Embedding(vocab, d), nn.Embedding(24, d)
        self.block, self.out = nn.TransformerEncoderLayer(d, 4, 96, 0.0, batch_first=True, norm_first=True), nn.Linear(d, vocab)

    def forward(self, x):
        n = x.shape[1]
        mask = torch.triu(torch.full((n, n), float("-inf"), device=x.device), 1) if self.causal else None
        return self.out(self.block(self.emb(x) + self.pos(torch.arange(n, device=x.device)), src_mask=mask))


class Mixed(nn.Module):
    def __init__(self):
        super().__init__()
        self.a, self.b = nn.Linear(20, 64), nn.Linear(64, 5)

    def forward(self, x):
        h = F.relu(self.a(x))
        return self.b(h - h.mean(0, keepdim=True))  # the mean over the batch, where one over the units was meant


class Unused(nn.Module):
    def __init__(self):
        super().__init__()
        self.a, self.extra, self.b = nn.Linear(20, 64), nn.Linear(64, 64), nn.Linear(64, 5)

    def forward(self, x):
        self.extra(torch.zeros(1, 64, device=x.device))
        return self.b(F.relu(self.a(x)))


def pictures(seed):
    g = torch.Generator().manual_seed(seed)
    y = torch.randint(0, 5, (256,), generator=g)
    x = torch.randn(256, 3, 12, 12, generator=g) * 0.5 + torch.randn(5, 3, 1, 1, generator=torch.Generator().manual_seed(9))[y]
    return loader(x, y)


def text(seed):
    g = torch.Generator().manual_seed(seed)
    start = torch.randint(0, 30, (256, 1), generator=g)
    return DataLoader(TensorDataset((start + 7 * torch.arange(17)) % 30), batch_size=16, shuffle=True)


def lm(device, causal=True):
    m = Tiny(causal).to(device)
    return {"model": m, "optimizer": torch.optim.AdamW(m.parameters(), 1e-3), "train": text(0), "task": "lm", "forward": lambda m, b: m(b[0][:, :-1]), "labels": lambda b: b[0][:, 1:],
            "loss": lambda m, b: F.cross_entropy(m(b[0][:, :-1]).flatten(0, 1), b[0][:, 1:].flatten())}


def regression(device, seed=0):
    x = torch.randn(256, 8, generator=torch.Generator().manual_seed(seed))
    y = (x[:, :1] * 2 - x[:, 1:2]) + 0.1
    m = nn.Sequential(nn.Linear(8, 64), nn.GELU(), nn.Linear(64, 1)).to(device)
    return {"model": m, "optimizer": torch.optim.Adam(m.parameters(), 3e-3), "train": loader(x, y), "loss": lambda m, b: F.mse_loss(m(b[0]), b[1]), "forward": lambda m, b: m(b[0]), "labels": lambda b: b[1], "task": "regress"}


def frozen_backbone(device, say):
    m = mlp()
    for p in m[0].parameters():
        p.requires_grad = False
    return kit(m, loader(*blobs(0)), device, **({"frozen": ["0."]} if say else {}))


def no_zero(m, b, o):
    F.cross_entropy(m(b[0]), b[1]).backward()
    o.step()


def good_step(m, b, o):
    o.zero_grad()
    F.cross_entropy(m(b[0]), b[1]).backward()
    nn.utils.clip_grad_norm_(m.parameters(), 1.0)
    o.step()


def forgot_head(device):
    m = mlp().to(device)
    return kit(m, loader(*blobs(0)), device, optimizer=torch.optim.Adam(m[:-1].parameters(), 1e-3))


def dead_units(device):
    m = mlp()
    with torch.no_grad():
        m[0].bias.fill_(-30)
    return kit(m, loader(*blobs(0)), device)


def in_eval(device):
    m = Conv().eval()
    return kit(m, pictures(0), device)


def mismatched(device):
    x, y = blobs(0, n=128)
    x, y = x.repeat(4, 1), y.repeat(4)
    return kit(mlp(), loader(x, y[torch.randperm(len(y), generator=torch.Generator().manual_seed(3))]), device)


def ordered(device):
    x, y = blobs(0)
    o = y.argsort()
    return kit(mlp(), loader(x[o], y[o], shuffle=False), device)


def leaky(device):
    x, y = blobs(0)
    m = nn.Linear(25, 5)
    with torch.no_grad():
        m.weight.zero_()
        m.weight[:, 20:] = 6 * torch.eye(5)
    return kit(m, loader(torch.cat([x, F.one_hot(y, 5).float()], 1), y), device)


def with_nan(device):
    x, y = blobs(0)
    x[::7, 3] = float("nan")
    return kit(mlp(), loader(x, y), device)


class Slow(torch.utils.data.Dataset):
    def __init__(self):
        self.x, self.y = blobs(0)

    def __len__(self):
        return len(self.x)

    def __getitem__(self, i):
        time.sleep(0.004)
        return self.x[i], self.y[i]


# name: (what must be found, how to make it)
BUGS = {
    "softmax before the loss": ("softmax", lambda d: kit(mlp(end=(nn.Softmax(-1),)), loader(*blobs(0)), d)),
    "zero_grad forgotten": ("zero_grad", lambda d: kit(mlp(), loader(*blobs(0)), d, step=no_zero)),
    "head not in the optimizer": ("optimizer", forgot_head),
    "layer without use": ("unused", lambda d: kit(Unused(), loader(*blobs(0)), d)),
    "learning rate 1000 times too high": (("updates", "one_batch"), lambda d: kit(mlp(), loader(*blobs(0)), d, lr=3.0)),
    "learning rate 0.0000001": (("updates", "one_batch"), lambda d: kit(mlp(), loader(*blobs(0)), d, lr=1e-7)),
    "dead ReLU": ("dead", dead_units),
    "eval mode": ("mode", in_eval),
    "labels don't belong to inputs": ("labels", mismatched),
    "sorted data": ("order", ordered),
    "examples of a batch mixed": ("mixing", lambda d: kit(Mixed(), loader(*blobs(0)), d)),
    "no causal mask": ("future", lambda d: lm(d, causal=False)),
    "vanishing gradients": ("vanishing", lambda d: kit(mlp(act=nn.Sigmoid, depth=10), loader(*blobs(0)), d)),
    "label in the input": ("start", leaky),
    "nan in the inputs": ("inputs", with_nan),
    "inputs not scaled": ("inputs", lambda d: kit(mlp(), loader(blobs(0)[0] * 300 + 900, blobs(0)[1]), d)),
    "all labels the same": ("labels", lambda d: kit(mlp(), loader(blobs(0)[0], torch.zeros(512, dtype=torch.long)), d)),
    "forgotten freeze": ("frozen", lambda d: frozen_backbone(d, False)),
    "slow loader": ("loader", lambda d: kit(mlp(), DataLoader(Slow(), batch_size=32, shuffle=True), d)),
}
SOUND = {
    "small network": lambda d: kit(mlp(), loader(*blobs(0)), d),
    "own step with clipping": lambda d: kit(mlp(), loader(*blobs(1)), d, step=good_step),
    "convolutions, batch norm, dropout": lambda d: kit(Conv(), pictures(0), d),
    "language model": lambda d: lm(d),
    "regression": lambda d: regression(d),
    "frozen on purpose": lambda d: frozen_backbone(d, True),
    "two classes, 9 to 1": lambda d: kit(mlp(classes=2), loader(blobs(0)[0], (blobs(0)[1] == 0).long() * (torch.rand(512, generator=torch.Generator().manual_seed(1)) < 0.5).long()), d),
    "deep with GELU": lambda d: kit(mlp(act=nn.GELU, depth=5), loader(*blobs(2)), d),
    "noisy data": lambda d: kit(mlp(), loader(*blobs(0, noise=4.0)), d, lr=3e-3),
    "SGD with momentum": lambda d: (lambda k: {**k, "optimizer": torch.optim.SGD(k["model"].parameters(), 0.05, momentum=0.9)})(kit(mlp(), loader(*blobs(3)), d)),
}


def selftest(examine, device, as_json=False):
    torch.set_num_threads(1)  # these models are tiny: more threads only wait for each other
    missed, wrong, rows = [], [], []

    def run(make):
        def f(seed, dev):
            torch.manual_seed(seed)
            return make(dev)
        return [x for x in examine(f, device, 150) if x["level"] in ("bad", "warn")]
    for name, (want, make) in BUGS.items():
        ids = [x["id"] for x in run(make)]
        hit = any(w in ids for w in ((want,) if isinstance(want, str) else want))
        rows.append((("found " if hit else "MISSED"), name, ids))
        if not hit:
            missed.append(name)
    for name, make in SOUND.items():
        found = run(make)
        rows.append((("quiet " if not found else "WRONG "), name, [f"{x['id']}: {x['text']}" for x in found]))
        if found:
            wrong.append(name)
    if as_json:
        print(json.dumps({"bugs": len(BUGS), "found": len(BUGS) - len(missed), "sound": len(SOUND), "false_alarms": len(wrong), "missed": missed, "wrong": wrong}))
    else:
        for r in rows:
            print(f"{r[0]} {r[1]}: {', '.join(r[2]) or 'nothing'}")
        print(f"\n{len(BUGS) - len(missed)} of {len(BUGS)} planted bugs found, {len(wrong)} of {len(SOUND)} sound trainings blamed. torch {torch.__version__} on {device}.")
    return 0 if not missed and not wrong else 1


if __name__ == "__main__":
    sys.exit("Run it with: torchdoctor.py selftest")
