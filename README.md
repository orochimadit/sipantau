# SIPANTAU — Sistem Prediksi & Peringatan Dini Kualitas Udara Kalimantan Barat

Prototipe sistem prediksi ISPU ($\text{PM}_{2.5}$) dan deteksi anomali sensor berbasis web untuk mendukung mitigasi dampak kebakaran hutan dan lahan di Kalimantan Barat (**Target TKT 3 — Hibah Penelitian Dosen Pemula (PDP) 2026**, Kontrak No. `290/C3/DT.05.00/PL-BARU/2026`).

- **URL Produksi (Target):** `https://sipantau.aqiladigital.com`
- **Repositori:** `git@github.com:orochimadit/sipantau.git`
- **Publikasi Ilmiah Terkait:** *Air Quality, Atmosphere & Health* (Springer, Scopus Q2) — DOI: [`10.1007/s11869-026-02155-6`](https://link.springer.com/article/10.1007/s11869-026-02155-6)

## Fitur Utama
1. **Peta & Inventaris 8 Stasiun AQMS Kalimantan Barat**: Visualisasi geospasial interaktif (Leaflet) beserta statistik 80.400 rekaman per jam (Jan 2021–Agu 2025).
2. **Simulator Prediksi Multi-Horizon & Deteksi Anomali (*Isolation Forest*)**: Pemeriksaan konsistensi stoikiometri $\text{PM}_{2.5}$–$\text{CO}$–$\text{SO}_2$, prediksi $t+1$, $t+3$, dan $t+6$ jam, serta rekomendasi aksi mitigasi kesehatan (Permen LHK P.14/2020).
3. **Eksplorasi Episode Kabut Asap Riil**: Penelusuran deret waktu puncak kabut asap dan tren bulanan jaringan AQMS Kalimantan Barat.
4. **Benchmark Model & Pelacak Kimia**: Komparasi *Linear Regression* ($R^2 = 0{,}19$), *Random Forest* ($R^2 = 0{,}62$), dan *Deep LSTM* ($R^2 = 0{,}89$) serta bobot fitur CO (`68,8%`).

## Menjalankan Secara Lokal
```bash
python -m http.server 8080
```
Lalu buka `http://localhost:8080` di browser.

Untuk memperbarui berkas JSON dari dataset mentah `ISPU Kalbar.csv`:
```bash
python scripts/prepare_data.py
```

## Panduan Deploy ke VPS (`sipantau.aqiladigital.com`)

### 1. Arahkan DNS Subdomain
Pada manajemen DNS domain `aqiladigital.com`, tambahkan **A Record**:
- **Name/Host:** `sipantau`
- **Value:** `<IP_PUBLIC_VPS_ANDA>`

### 2. Clone di VPS & Konfigurasi Nginx
```bash
sudo mkdir -p /var/www/sipantau
sudo git clone https://github.com/orochimadit/sipantau.git /var/www/sipantau
sudo cp /var/www/sipantau/deploy/nginx-sipantau.conf /etc/nginx/sites-available/sipantau
sudo ln -s /etc/nginx/sites-available/sipantau /etc/nginx/sites-enabled/
sudo nginx -t && sudo systemctl reload nginx
```

### 3. Aktifkan HTTPS (Certbot)
```bash
sudo certbot --nginx -d sipantau.aqiladigital.com
```
