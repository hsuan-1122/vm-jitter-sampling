# docs/ — offline reference for the FT232H + MCP3008 hardware validation (downloaded 2026-12-09)
- datasheets/MCP3004-MCP3008-Data-Sheet-DS20001295.pdf — Microchip (URL from partB HARDWARE.md)
- datasheets/DS_FT232H.pdf — **missing**: ftdichip.com refuses automated downloads (403); download it in a browser
- pyftdi/*.html — https://eblot.github.io/pyftdi/ : api_spi, installation, pinout, features, api_ftdi, api_usbtools, troubleshooting (HTML only, no CSS/images)
- offline/wheels — pyftdi 0.57.2, pyusb 1.3.1, pyserial 3.5 (pip install --no-index -f docs/offline/wheels pyftdi)
- offline/rpms — Fedora 42 python3-pyftdi 0.56.0, python3-pyusb 1.3.1, python3-pyserial 3.5 (sudo dnf install docs/offline/rpms/*.rpm)
