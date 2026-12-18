"""ECDH ve HE karşılaştırma grafikleri -> results/plots/*.png

Kullanım: python src/plot_results.py   (matplotlib gerekir)
"""
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import pandas as pd

from ecdh_psi import ECDHParty

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "results" / "plots"
SERIES = {"ECDH": "#2a78d6", "HE": "#eb6834"}
SIZES = [1000, 10000, 100000]


def ecdh_comm_mb(n: int) -> float:
    """API'deki ECDH turunun tel üzerindeki boyutu: 32 baytlık nokta = 44 karakter base64.

    A kendi n noktasını yollar; B kendi noktalarını ve A'nınkileri (çift maskeli) döner.
    """
    point = len(ECDHParty("x").mask_raw_items(["a"])[0])
    b64 = 4 * ((point + 2) // 3) + 3  # tırnaklar ve virgül
    return 3 * n * b64 / 2**20


def chart(name, title, ylabel, data, fmt, note):
    fig, ax = plt.subplots(figsize=(8, 5), dpi=200)
    for label, values in data.items():
        ax.plot(SIZES, values, color=SERIES[label], lw=2, marker="o", ms=8, label=label)
    for i, x in enumerate(SIZES):
        top = max(data, key=lambda k: data[k][i])
        for label, values in data.items():
            ax.annotate(fmt(values[i]), (x, values[i]), textcoords="offset points",
                        xytext=(0, 9 if label == top else -16), ha="center", fontsize=9, color="#333333")
    ax.set(xscale="log", yscale="log", xlabel="Kayıt sayısı (şirket başına)", ylabel=ylabel)
    ax.set_title(title, loc="left", fontsize=13)
    ax.set_xticks(SIZES, ["1.000", "10.000", "100.000"])
    ax.margins(x=0.08, y=0.15)
    ax.minorticks_off()
    ax.grid(axis="y", color="#e5e5e5", lw=0.8)
    ax.spines[["top", "right"]].set_visible(False)
    ax.legend(frameon=False)
    fig.text(0.01, 0.01, note, fontsize=7.5, color="#666666")
    fig.tight_layout(rect=(0, 0.05, 1, 1))
    fig.savefig(OUT / name)
    plt.close(fig)


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    ecdh = pd.read_csv(ROOT / "results" / "psi_benchmarks.csv")
    he = pd.read_csv(ROOT / "results" / "he_psi_benchmarks.csv")
    ecdh, he = (d[d.feature_type == "email"].set_index("dataset_size").loc[SIZES] for d in (ecdh, he))

    chart("sure.png", "Çalışma süresi", "saniye (log)",
          {"ECDH": list(ecdh.execution_time_sec), "HE": list(he.execution_time_sec)},
          lambda v: f"{v:.2g} sn" if v < 10 else f"{v:.0f} sn",
          "Alan: e-posta. İki algoritma farklı bilgisayarlarda ölçüldü; süreler yaklaşık kıyastır.")
    chart("iletisim.png", "İletişim maliyeti (iki yön toplamı)", "MB (log)",
          {"ECDH": [ecdh_comm_mb(n) for n in SIZES], "HE": list(he.comm_up_mb + he.comm_down_mb)},
          lambda v: f"{v:.2g} MB" if v < 10 else f"{v:.0f} MB",
          "Alan: e-posta. HE: ölçüm. ECDH: API mesaj biçiminden hesap (base64).")
    chart("bellek.png", "Bellek kullanımı (süreç toplam RSS)", "MB (log)",
          {"ECDH": list(ecdh.total_rss_memory_mb), "HE": list(he.total_rss_memory_mb)},
          lambda v: f"{v:.0f} MB",
          "Alan: e-posta. HE tepe değer, ECDH çalışma sonu değeri; farklı bilgisayarlar.")


if __name__ == "__main__":
    main()
