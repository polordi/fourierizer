"""Figures and table for chapter 10 of the theory document: the 8 thesis examples, v1 against v2.

v1 results are the WAVs the thesis notebook produced (kept outside the repo, like the sounds);
v2 results are rendered here with the reference engine, with the same parameters
(examples/thesis_examples.py). Both are analysed on the same display grid.

    python examples/theory_fourierizer.py [--v1 DIR]

Needs v1/Documentadas/ (the thesis sounds) and the v1 result WAVs. Writes PDFs and a .tex table
to docs/theory/generated/. The outputs are committed, so CI does not need the sounds.
"""

from __future__ import annotations

import argparse
import math
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
from matplotlib.colors import LinearSegmentedColormap

from fourierizer_ref import Grid, render, stft
from fourierizer_ref.audio import load
from fourierizer_ref.stft import bin_freqs, frame_times

from thesis_examples import EXAMPLES, SOUNDS, SR, make_layer

REPO = Path(__file__).resolve().parents[2]
OUT = REPO / "docs" / "theory" / "generated"
V1_DEFAULT = Path.home() / "Documents" / "Tesis" / "Muestras" / "Resultados"
INK, MUTED = "#16181A", "#5A6068"
DISPLAY = Grid("hann", L=2048, H=256)
RAMP = LinearSegmentedColormap.from_list("ink", [(0, "#FFFFFF"), (0.55, "#F28C28"), (1, "#16181A")])


def mono(x: np.ndarray) -> np.ndarray:
    return x.mean(axis=0) if x.ndim == 2 else x


def tf(x: np.ndarray) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    X = stft(mono(x), DISPLAY)
    return np.abs(X) ** 2, frame_times(X.shape[0], DISPLAY, SR), bin_freqs(DISPLAY, SR)


def align(A: np.ndarray, B: np.ndarray, max_lag: int = 40) -> tuple[np.ndarray, np.ndarray]:
    """Shift two power spectrograms (frames × bins) so their energy envelopes line up."""
    ea, eb = np.log(A.sum(1) + 1e-20), np.log(B.sum(1) + 1e-20)

    def score(lag: int) -> float:
        a, b = ea[max(0, lag):], eb[max(0, -lag):]
        m = min(len(a), len(b))
        return float(np.corrcoef(a[:m], b[:m])[0, 1])

    lag = max(range(-max_lag, max_lag + 1), key=score)
    A, B = A[max(0, lag):], B[max(0, -lag):]
    m = min(len(A), len(B))
    return A[:m], B[:m]


def lsd(y: np.ndarray, ref: np.ndarray, floor_db: float = -60) -> float:
    """Log-spectral distance [dB]: RMS difference of the two spectrograms, each relative to its
    own maximum, over the cells where either is above floor_db (both clipped 20 dB below it)."""
    A, B = align(tf(y)[0], tf(ref)[0])
    a = np.maximum(10 * np.log10(A / A.max() + 1e-12), floor_db - 20)
    b = np.maximum(10 * np.log10(B / B.max() + 1e-12), floor_db - 20)
    cells = (a > floor_db) | (b > floor_db)
    return float(np.sqrt(np.mean((a[cells] - b[cells]) ** 2)))


def v1_alignment(s1, s2) -> tuple[int, int, int]:
    """How the v1 notebook (resize_stft + aligner) resampled the columns of the two tables:
    (layer whose columns were resampled, columns before, columns after). Pure arithmetic on the
    table sizes, copied from the notebook, so it does not need librosa."""
    info = []
    for s in (s1, s2):
        cols = 1 + load(SOUNDS / s.file, SR).shape[-1] // s.H          # librosa.stft, center=True
        info.append((cols, ((cols - 1) * s.H + s.L) / SR, s.H))      # the notebook's "duration"
    short, long_ = (0, 1) if info[0][1] < info[1][1] else (1, 0)
    aligned = math.floor(info[short][1] / (info[long_][2] / SR))     # long table cut to that duration
    c_short = info[short][0]
    if aligned == c_short:
        return 0, c_short, c_short
    return (short + 1, c_short, aligned) if c_short < aligned else (long_ + 1, aligned, c_short)


def slug(name: str) -> str:
    return name.replace("fourierized ", "").replace(" ", "-")


def panel(ax, y: np.ndarray, title: str, s1, s2, tmax: float, floor_db: float = -80) -> None:
    P, t, f = tf(y)
    db = 10 * np.log10(P.T + 1e-20)
    db = np.clip(db - db.max(), floor_db, 0)
    ax.pcolormesh(t, np.maximum(f, 20), (db - floor_db) / -floor_db, cmap=RAMP, shading="auto",
                  vmin=0, vmax=1, rasterized=True)
    for s, ls in ((s1, "--"), (s2, ":")):
        lo = max(s.fmin, 30)
        ax.add_patch(plt.Rectangle((0, lo), s.dur, s.fmax - lo, fill=False, ls=ls, lw=1.0, ec=INK))
    ax.set_yscale("log"); ax.set_ylim(30, SR / 2); ax.set_xlim(0, tmax)
    ax.set_title(title, fontsize=9, loc="left", color=INK)
    ax.tick_params(labelsize=7, colors=MUTED)
    for sp in ax.spines.values():
        sp.set_color(MUTED); sp.set_linewidth(0.6)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--v1", type=Path, default=V1_DEFAULT, help="folder with the v1 result WAVs")
    args = ap.parse_args()
    if not SOUNDS.exists() or not args.v1.exists():
        raise SystemExit(f"Needs the thesis sounds ({SOUNDS}) and the v1 results ({args.v1}).")
    OUT.mkdir(parents=True, exist_ok=True)

    rows = []
    for name, s1, s2 in EXAMPLES:
        v1 = load(args.v1 / f"{name}.wav", SR)
        hard = render([make_layer(s1, True), make_layer(s2, True)], SR, trim_db=-80)
        soft = render([make_layer(s1, False), make_layer(s2, False)], SR, trim_db=-80)
        rows.append((name, s1, s2, v1_alignment(s1, s2), lsd(v1, hard), lsd(soft, hard)))

        tmax = max(v1.shape[-1], soft.shape[-1]) / SR
        fig, axes = plt.subplots(1, 2, figsize=(9, 2.5), sharey=True, constrained_layout=True)
        panel(axes[0], v1, "v1 (tesis)", s1, s2, tmax)
        panel(axes[1], soft, "v2 (motor actual)", s1, s2, tmax)
        axes[0].set_ylabel("Hz", fontsize=8, color=MUTED)
        for ax in axes:
            ax.set_xlabel("s", fontsize=8, color=MUTED)
        fig.savefig(OUT / f"fz-{slug(name)}.pdf", dpi=150)
        plt.close(fig)
        print(f"{name:26s} v1 resampled {rows[-1][3]} · LSD v1 {rows[-1][4]:5.1f} dB · v2 soft {rows[-1][5]:4.1f} dB")

    lines = [
        f"{n.replace('fourierized ', '').capitalize()} & {a.L}/{a.H} & {b.L}/{b.H} & "
        f"{al[0]}: {al[1]} $\\to$ {al[2]} & {e1:.1f} & {e2:.1f} \\\\"
        for n, a, b, al, e1, e2 in rows
    ]
    (OUT / "tabla-v1v2.tex").write_text(
        "% generated by python/examples/theory_fourierizer.py — do not edit\n"
        "\\begin{tabular}{lrrcrr}\n\\toprule\n"
        " & \\multicolumn{2}{c}{$L/H$} & Columnas remuestreadas & \\multicolumn{2}{c}{Distancia [dB]} \\\\\n"
        "\\cmidrule(lr){2-3}\\cmidrule(lr){5-6}\n"
        "Ejemplo & Capa 1 & Capa 2 & en la v1 (capa: antes $\\to$ después) & v1 & v2 suave \\\\\n\\midrule\n"
        + "\n".join(lines) + "\n\\bottomrule\n\\end{tabular}\n", encoding="utf-8")


if __name__ == "__main__":
    main()
