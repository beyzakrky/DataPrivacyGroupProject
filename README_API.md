# PSI FastAPI Arka Ucu (`src/api.py`)

Şirket A (koordinatör) ve Şirket B (sunucu) aynı FastAPI uygulamasını iki ayrı portta çalıştırır. Ham e-posta ve telefon verileri ağ üzerinden asla gönderilmez; Şirket A yalnızca `sirketA`, Şirket B yalnızca `sirketB` dosyalarını okur.

## Kurulum

```bash
pip install -r requirements.txt
```

## Servisleri Başlatma

İki ayrı terminalde çalıştırın:

**1. Terminal — Şirket B (port 8001):**
```bash
uvicorn api:app --app-dir src --port 8001
```

**2. Terminal — Şirket A (port 8000):**
```bash
uvicorn api:app --app-dir src --port 8000
```

Şirket A varsayılan olarak `http://127.0.0.1:8001` adresine bağlanır. Farklı bir adres için `B_URL` ortam değişkenini ayarlayabilirsiniz.

## Örnek Çağrılar

### curl (Linux / macOS / WSL)

```bash
# ECDH PSI çalıştırma
curl -X POST http://127.0.0.1:8000/psi/run \
  -H "Content-Type: application/json" \
  -d '{"algorithm": "ecdh", "size": 1000, "feature": "email"}'

# Kayıtlı benchmark sonuçları ve sağlık kontrolü
curl http://127.0.0.1:8000/results
curl http://127.0.0.1:8000/health
```

### PowerShell (Windows)

```powershell
# ECDH PSI çalıştırma
$body = @{ algorithm = "ecdh"; size = 1000; feature = "email" } | ConvertTo-Json
Invoke-RestMethod -Method Post -Uri "http://127.0.0.1:8000/psi/run" `
  -ContentType "application/json" -Body $body

# Kayıtlı benchmark sonuçları
Invoke-RestMethod -Uri "http://127.0.0.1:8000/results"
```

Geçerli parametre değerleri:
- `algorithm`: `"ecdh"` | `"he"`
- `size`: `1000` | `10000` | `100000`
- `feature`: `"email"` | `"phone"` | `"combined"`

## HE (APSI) Notu

`apsi` kütüphanesi yalnızca **Linux / WSL** ortamında çalışır (kurulum için bkz. `README_HE.md`). Windows üzerinde `"algorithm": "he"` çağrıldığında servis `HTTP 501` döndürür.

## Test

```bash
python src/test_api.py
```
