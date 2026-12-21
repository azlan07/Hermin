# Changelog

## Unreleased · main

- Tombol cek dan jalankan update untuk Hermes, 9Router, dan OpenCode di menu Layanan native.
- Perbaikan dari audit 2026-12-21: dashboard tetap hidup pada `config.yaml` yang tidak lazim; pemulihan privasi tidak menurunkan backend terminal dan menghormati batas memory; restore menangani skill symlink, beda filesystem, dan batas path; backup menyertakan folder `bin/`/`tools/` di dalam skill.
- Editor Soul/memory/.env/unit menolak menimpa file yang berubah di disk; pengosongan nilai `.env` meminta konfirmasi; `export` diterima.
- Secret dari config/unit tidak lagi dikirim lewat `/api/state`; endpoint `/api/sessions` dihapus.
- Perbaikan UI: log layanan terlihat, pilihan model tidak ter-reset, pesan error utuh, halaman tersimpan di URL, copy dan tata letak.

- Panduan setup resmi diperjelas: path Hermes eksplisit, npm prefix OpenCode v2, source 9Router, PATH/nvm/systemd, pemisahan repo/data, dan alur setup baru versus restore.

- Logo HERMIN direkonstruksi menjadi SVG outlined dan PNG HD transparan; dua preview dashboard ditambahkan ke README.

- Ringkasan menempatkan token, estimasi USD/IDR, dan request di bagian atas.
- Konversi USD/IDR referensi harian BI via Frankfurter dengan tanggal, cache, dan indikator kurs lama.
- Usage langsung Hermes/OpenCode disandingkan dengan 9Router; rute localhost 9Router dikeluarkan dari hitungan langsung agar tidak dobel.
- Default model kedua agent dan model terakhir 9Router ditampilkan dalam ilustrasi koneksi.
- Kabel beranimasi mengikuti kesiapan layanan/rute; kondisi offline/provider langsung, jeda animasi, dan reduced motion didukung.
- Pengujian perhitungan, rute, missing schema, fallback kurs, dan state diagram.

## 0.0.1-beta

Rilis beta awal dengan kontrol layanan, model, Skill Manager, backup/restore data lokal, installer Linux dan update GitHub. Lihat RELEASE_NOTES.md.
