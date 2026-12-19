# lib/

`libgomp.so.1` is the GNU OpenMP runtime (GCC 10.2.1), extracted unchanged from Debian bullseye `libgomp1_10.2.1-6_amd64.deb`.
LightGBM needs it and Vercel's Python runtime does not provide it. `app.py` preloads it on Linux before anything imports LightGBM.

Provenance (checked 2026-12-19):
- .deb SHA-256 `4530c95aefa48e33fd8cf4acbe5c4b559dbe7bdf4c56469986c83a203982cef1`, equal to the value in Debian's `bullseye/main/binary-amd64/Packages.xz` fetched over HTTPS.
- Extracted `libgomp.so.1` SHA-256 `e80b85fef97ff22f2ce71b5438ba6effada3d635498336d836df95647f7325b9`.

Licence: GPLv3 with the GCC Runtime Library Exception. Source: https://packages.debian.org/bullseye/libgomp1 (gcc-10).
Local Windows/macOS development does not use this file.
