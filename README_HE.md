# HE tabanlı PSI (APSI / PyAPSI)

Kod: `src/he_psi.py` (protokol), `src/benchmark_he_psi.py` (ölçüm). Sonuç: `results/he_psi_benchmarks.csv`.

## Kurulum (Windows -> WSL Ubuntu)
`apsi` PyPI'da hazır Linux tekerleği yalnızca Python<=3.10 için var ve AVX512 gerektiren
tekerlek AVX512'siz CPU'da `Illegal instruction` verir. Kaynaktan derleyin (Python 3.12, ~10-15 dk):

```bash
python3 -m venv ~/apsi_venv && source ~/apsi_venv/bin/activate
pip install cmake ninja setuptools wheel pybind11 pandas psutil
# sistemde zip/unzip yoksa (vcpkg bootstrap ister) kurun: sudo apt install zip unzip
pip install --no-build-isolation apsi==0.3.0
```

## Kullanım
```python
from he_psi import run_psi_he
count = run_psi_he(items_a, items_b)   # A = istemci (sorgu), B = sunucu (DB)
```
Backend (4. kişi) için arayüz ECDH ile aynı: `list[str], list[str] -> int`.
`stats={}` verilirse faz süreleri ve iletişim boyutu doldurulur.

```bash
python src/benchmark_he_psi.py            # 1000 10000 100000
python src/benchmark_he_psi.py 1000       # tek boyut
```

## Notlar
- APSI kesişimin kendisini istemciye verir (PSI); ECDH kodu yalnızca sayıyı (PSI-CA) döndürüyor. Karşılaştırmada sadece sayı kullanıldı.
- Windows'ta çalışmaz; backend'in HE'yi çağırması için Linux/WSL gerekir.
- Parametreler `make_params`: poly 8192, 3 hash, tablo boyutu sorgu sayısının ~1.3 katı.
