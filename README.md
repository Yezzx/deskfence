# ▦ DeskFence

**Rapikan desktop Windows sekali klik, termasuk pakai perintah bahasa biasa ke AI.**

DeskFence mengelompokkan file di desktop ke dalam "fence" per kategori (Dokumen, Gambar, Kode, Installer, dan lain-lain). Aplikasi ini bisa memindahkan file yang berserakan ke folder yang rapi, membersihkan nama file seperti `Copy of ...` atau `(1)`, dan menjalankan perintah seperti *"kumpulin semua file skripsi ke folder Skripsi"* lewat Gemini. Setiap perubahan ditampilkan dulu sebelum dijalankan dan bisa dibatalkan dengan **Undo**.

Cukup Python 3.8+, tanpa library tambahan (GUI memakai tkinter bawaan Python).

![Demo DeskFence](docs/demo.gif)

## Fitur

| | |
|---|---|
| 🗂️ **Tampilan fence** | File dikelompokkan otomatis ke 10+ kategori berdasarkan ekstensi, plus fence **Hari Ini** untuk file yang baru diubah. File yang sudah dirapikan diberi tanda ✓ hijau. |
| ✨ **Rapikan per kategori** | File berserakan dipindah ke `Desktop\DeskFence\<Kategori>`. Shortcut dan folder tidak pernah disentuh. |
| ✏️ **Rapikan nama** | Menghapus `Copy of`, ` - Copy`, `(1)`, spasi/underscore ganda, dan menyeragamkan ekstensi jadi huruf kecil. Nama yang bentrok otomatis diberi nomor, jadi tidak ada file yang tertimpa. |
| 🤖 **Perintah AI** | Tulis keinginanmu dalam bahasa sehari-hari, Gemini menyusun rencana pindah/ganti nama. Yang dikirim hanya **nama file, ukuran, dan tanggal**, bukan isi file. |
| 👀 **Pratinjau** | Semua aksi menampilkan tabel *Sekarang → Jadi* dan baru berjalan setelah kamu klik **Jalankan**. |
| ↩️ **Undo** | Setiap aksi dicatat (50 riwayat terakhir), jadi semua file bisa dikembalikan ke posisi semula. |
| 🔍 **Cari & buka** | Cari file (Ctrl+F), klik dua kali untuk membuka, klik kanan untuk ganti nama atau membuka lokasinya. |

## Screenshot

| Sebelum dirapikan | Sesudah dirapikan |
|---|---|
| ![Desktop berantakan](docs/1-berantakan.png) | ![Desktop rapi](docs/3-rapi.png) |

| Pratinjau "Rapikan nama" | Perintah AI |
|---|---|
| ![Pratinjau rapikan nama](docs/2-rapikan-nama.png) | ![Perintah AI](docs/4-perintah-ai.png) |

## Cara pakai

1. Pasang [Python](https://www.python.org/downloads/). Di layar pertama installer, centang **Add python.exe to PATH**.
2. Download repo ini (**Code → Download ZIP**), lalu ekstrak ke folder di luar Desktop, misalnya `C:\DeskFence`.
3. Klik dua kali **`jalankan.bat`**.

Mau merapikan folder lain, misalnya Downloads? Klik ikon 📂 di aplikasi, atau jalankan:

```bash
python deskfence.py "C:\Users\NAMA\Downloads"
```

**Bikin file `.exe`:** klik dua kali `build_exe.bat`. Hasilnya muncul di `dist\DeskFence.exe` dan bisa dipakai tanpa Python.

**Perintah AI:** buat API key gratis di [aistudio.google.com/apikey](https://aistudio.google.com/apikey), lalu tempel di jendela 🤖 Perintah AI. Key disimpan lokal di `%USERPROFILE%\.deskfence\config.json`. Bisa juga lewat variabel lingkungan `GEMINI_API_KEY`.

## Cara kerja

```
scan()  ──►  fence per kategori  ──►  plan_*()  ──►  pratinjau  ──►  apply_plan()  ──►  history.json
                                         ▲                                              │
                              Gemini (opsional) ◄── nama + ukuran + tanggal file         └──►  undo_last()
```

- **Aman dari tabrakan nama.** `unique_path()` selalu mencari nama yang belum dipakai (`file (1).pdf`, `file (2).pdf`, ...).
- **Jawaban AI disaring.** Path folder dari AI dibersihkan dari `..` dan karakter ilegal, maksimal 3 tingkat, dan selalu berada di dalam folder `DeskFence`. Ekstensi file tidak boleh diubah.
- **Rename beda huruf besar-kecil di Windows** (misalnya `Laporan.PDF` jadi `Laporan.pdf`) dilakukan lewat nama sementara, karena NTFS tidak membedakan huruf besar-kecil.
- **Undo** mengembalikan file dengan urutan terbalik dan menghapus folder yang jadi kosong.

## Pengujian

Logika inti (scan, kategori, rename, rapikan, undo, dan penyaringan jawaban AI) diuji dengan `unittest` di desktop tiruan:

```bash
python -m unittest discover tests -v
```

## Struktur

```
deskfence.py      # aplikasi (logika inti + GUI tkinter)
jalankan.bat      # menjalankan aplikasi di Windows
build_exe.bat     # membuat DeskFence.exe dengan PyInstaller
tests/            # unit test logika inti
docs/             # screenshot dan GIF demo
```

## Lisensi

MIT © 2026 Riski Ismunandar

---

Dibuat oleh **[Riski Ismunandar](https://riskiismunandar.vercel.app)**, mahasiswa Teknik Komputer, Universitas Syiah Kuala · [LinkedIn](https://www.linkedin.com/in/riskiismunandar) · [GitHub](https://github.com/Yezzx)
