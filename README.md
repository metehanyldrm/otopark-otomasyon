# Otopark Otomasyon Sistemi

Sade, hızlı ve kurulum gerektirmeyen plaka-barkod tabanlı otopark otomasyon sistemi.

## Özellikler
- **Plakaya Barkod Oluşturma:** Girilen plakayı otomatik düzenler, benzersiz 12 haneli barkod numarası ve gerçek **Code 128** barkod grafiği üretir.
- **Fiş Baskısı:** Termal yazıcılar (80mm) ve standart yazıcılarla uyumlu sade fiş önizleme ve tek tıkla yazdırma (`Fişi Yazdır`).
- **Araç Çıkışı:** Barkod numarası veya plaka ile süre ve ücret hesaplayıp çıkış fişi üretir.
- **Admin Paneli (`/admin`):**
  - Kullanıcı adı: `admin`
  - Şifre: `admin123`
  - Günlük özet kartları (içerideki araç, giriş/çıkış sayısı, günlük gelir)
  - Araç/fiş arama, durum filtreleme, fiş tekrar yazdırma, çıkış onaylama ve kayıt silme
  - Otopark adı, saatlik ücret, ücretsiz ilk süre ve fiş alt notu ayarları

## Çalıştırma

```bash
python3 app.py
```

Tarayıcıdan açın:
- Ana Ekran (Giriş / Barkod / Fiş): `http://127.0.0.1:8080`
- Admin Paneli: `http://127.0.0.1:8080/admin`

## Masaüstü Uygulaması Olarak Kurulum (macOS)

Uygulamayı `.app` ve `.dmg` kurulum paketi olarak derlemek için:

```bash
bash scripts/build_mac_app.sh
```

Oluşturulan dosyalar:
- `dist/Otopark-Otomasyon-Kurulum.dmg`: Açıp **Otopark Otomasyon.app** uygulamasını **Applications** klasörüne sürükleyerek kurabilirsiniz.
- `dist/Otopark Otomasyon.app`: Doğrudan çift tıklayarak çalıştırabilirsiniz. Veriler `~/Library/Application Support/OtoparkOtomasyon/otopark.db` dosyasında saklanır.

## Testleri Çalıştırma

```bash
python3 -m unittest discover -s tests -v
```
