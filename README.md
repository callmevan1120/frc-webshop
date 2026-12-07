# FRC Webshop — custom storefront for Frappe/ERPNext

Kustomisasi **storefront FRC** di atas Webshop ERPNext: satu shell portal yang rapi,
halaman detail Quotation/Invoice bergaya marketplace, tampilan **All Products** mobile
yang ringkas dengan search kartu dan klik kartu untuk menambah qty, serta filter
tanggal ringkas untuk daftar Quotation/Invoice. Desktop tetap memakai layout asli;
filter tanggal tampil sebagai chip/popover.

Repo ini adalah **app Frappe mandiri** dengan nama app `frc_webshop`. Target:
Frappe/ERPNext 15–16 (lihat `pyproject.toml`).

## Isi

| File | Fungsi |
|------|--------|
| `pyproject.toml` | Metadata app yang dibaca bench/Frappe Cloud |
| `frc_webshop/hooks.py` | Hook asset, portal sidebar, invoice/order gate, validasi checkout, default delivery date |
| `frc_webshop/webshop_shell.py` | Portal sidebar, read-only Orders untuk FRC/admin, gate `/invoices`, izin detail invoice/Sales Order untuk admin |
| `frc_webshop/webshop_ui.py` | Endpoint aman `get_webshop_item_uoms` untuk detail Quotation dan Invoice |
| `frc_webshop/public/css/frc-webshop.css` | Styling shell, bottom nav, detail Quotation/Invoice, All Products search, List View mobile, chip/popover filter tanggal |
| `frc_webshop/public/js/frc-webshop.js` | Shell, bottom nav (termasuk Orders), builder detail, search/filter kartu, lazy price/UOM, klik kartu +qty, filter tanggal server-side |
| `frc_webshop/setup/frc_webshop_local.py` | Setup/teardown lokal untuk 48 Customer FRC (idempoten) |
| `frc_webshop/tests/test_webshop_ui.py` | Test regresi UI + hook + gate |
| `docs/frc-webshop-quickstart.md` | Alur lokal FRC → Finance → Gudang |

## Pasang di bench

```bash
bench get-app https://github.com/callmevan1120/frc-webshop.git
bench --site <site> install-app frc_webshop
bench build --app frc_webshop
bench --site <site> clear-cache
```

`bench get-app` memakai nama app dari `pyproject.toml`, yaitu `frc_webshop`.

## Pasang di Frappe Cloud

1. Buka **Apps → Add app**, masukkan URL repo GitHub di atas.
2. Tunggu build selesai, lalu tambahkan app ke bench dan deploy.
3. Install app `frc_webshop` di site yang sudah memiliki ERPNext.

## Data dan setup

App ini berisi UI, hook, dan patch setup toko; tidak membuat DocType baru. Patch
menyelaraskan Website Item dengan item yang dicentang dan menyetel
`products_per_page`, semuanya idempoten. Pastikan site sudah memiliki Webshop
Settings, Website Item, price list, dan user/customer FRC yang sesuai.

Item masuk katalog dengan mencentang **Tampilkan di Webshop** di form Item: saat
Item disimpan, Website Item dibuat atau disembunyikan mengikuti checkbox itu. Dua
syarat harus terpenuhi, kalau tidak centangnya dibatalkan dan alasannya muncul
sekaligus di form:

- item punya harga jual di price list aktif (**Webshop Settings → Price List**).
  Harga di `Standard Selling` saja tidak cukup, karena kartunya akan tampil tanpa
  harga dan checkout menolak;
- item bersistem stok punya stok di gudang FRC (item non-stok tidak dicek gudangnya).

Grup item tidak berpengaruh, termasuk grup yang dipakai menu POS — menu POS dibaca
dari POS Item Group, katalog toko dari Website Item, jadi keduanya tidak saling
mengubah. Item yang dinonaktifkan tetap tercentang tetapi hilang dari toko sampai
diaktifkan lagi (otomatis tampil lagi tanpa perlu dicentang ulang).

Tidak ada nama item, nama grup, nama gudang, atau nama price list di kode katalog:

- gudang sumber FRC dibaca dari **Webshop Settings → FRC Source Warehouse Type**
  (Warehouse Type), sumber yang sama dengan pemilihan gudang di cart. Tanpa tipe
  itu, item tidak bisa dicentang dan pesan kuning meminta mengaturnya;
- isi katalog = item yang dicentang, jadi item baru di grup mana pun bisa tampil
  tanpa mengubah kode;
- harga diambil dari price list yang diresolusi cart: **Customer → Default Price
  List** bila diisi, kalau kosong jatuh ke **Webshop Settings → Price List**. Jadi
  tiap customer FRC bisa memakai price list berbeda, dan default site bisa
  diganti kapan saja dari Desk tanpa mengubah kode. Item yang belum punya harga di
  price list aktif tampil tanpa harga, bukan dengan harga price list lain.

`frc_webshop/setup/frc_webshop_local.py` **hanya untuk site lokal `erp.localhost`**
dan akan menolak site lain. Jangan dijalankan di site online.

## Verifikasi

Test regresi dijalankan di app tujuan:

```bash
bench --site <site> run-tests --module frc_webshop.tests.test_webshop_ui
```

Pastikan semua test lolos sebelum deploy. Sebagian test memakai data FRC lokal
(`erp.localhost`), jadi siapkan fixture yang sama bila dijalankan di site lain.

## Batasan desain

- Dibuat untuk storefront FRC; jangan dipakai di site lain tanpa menyesuaikan
  data Customer, Website Item, dan price list.
- `enable_checkout = 1`: CTA cart adalah **Place Order**; checkout membuat Sales Order
  submitted. Native Webshop mewajibkan Payment Gateway Account. Patch `enable_checkout`
  tidak membuat akun gateway; ia hanya mengaktifkan checkout bila
  `Webshop Settings.payment_gateway_account` sudah menunjuk akun valid. Bila belum ada,
  patch mencatat error dan membiarkan checkout nonaktif; set akunnya lebih dulu, lalu
  jalankan `bench --site <site> execute frc_webshop.patches.enable_checkout.execute`.
  Tidak ada setting Accounts Payable dan tidak ada gateway online.
- Warna oranye `#ee4d2d` hanya untuk header/summary/banner/cart badge; tombol
  utama hitam.
- Harga, tanggal, dan status di detail **hanya** dari data Quotation/Sales Invoice
  yang ada. Detail Invoice memakai builder yang sama dengan Quotation, termasuk qty/UOM.
- All Products: search menyaring kartu di browser; semua kartu memakai satu aksi
  **Add to Quote**, dan kartu stok kosong disembunyikan. Klik kartu menambah 1 qty
  dan klik berikutnya menambah lagi. Gambar/harga dimuat bertahap, dan daftar di-cache 5 menit.
- Cart: qty bertambah/berkurang diperbarui di tempat tanpa overlay gelap atau rebuild
  seluruh tabel; total baris dan ringkasan ikut berubah.
- FRC melihat **Orders** read-only untuk Sales Order miliknya. Tidak ada tombol edit,
  submit, cancel, atau ubah delivery date.
- Finance membuat dan submit Sales Invoice manual dari Sales Order. Warehouse baru
  melepas SO setelah ada invoice submitted yang menutup net total SO; pembayaran tidak
  diminta di gate ini. Tidak ada auto-invoice dan tidak ada partial-invoice release.
- Delivery date SO default H+1 hanya untuk SO webshop (`order_type = Shopping Cart`);
  SO dari desk tidak diubah. Logistik bisa mengubahnya setelah SO submit.
- Admin/System Manager dibolehkan mengakses `/invoices`, detail `/invoices/<name>`,
  `/orders`, dan detail Sales Order; customer tetap lewat website permission.
  Non-FRC dan Guest tetap diblokir dari `/orders`.
- Filter tanggal daftar Quotation memakai `transaction_date`; daftar Invoice memakai
  `posting_date`. Filter dijalankan server-side lewat query param portal list.

## Status

Kode di repo ini disalin dari workspace lokal pada 2026-11-27 (v49). Patch
`enable_checkout` mengubah Webshop Settings; tidak ada DocType baru. Gate invoice
berada di app `warehouse_app` dan harus ikut di-deploy ke site cloud yang sama.
