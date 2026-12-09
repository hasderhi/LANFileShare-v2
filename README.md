<img src="src/assets/icon.png" alt="Logo" width=60>

# LANFileShare v2

Like its predecessor, a really simple, minimal LAN file sharing utility.
All you need are two devices connected to the same network. Start the server, scan the QR code, drop files in the browser.

![Preview image showing the desktop application as well as the web panel](/preview/image.png)

## Run

Requires Python 3.11+.

```bash
pip install -r requirements.txt
python main.py
```

On Linux you may also need Tk (`sudo apt install python3-tk`).

Press **Start server**, then scan the QR code or use **Open in browser** / **Copy link**. Other devices on the same network can upload, download and delete files in the shared folder.

### Without the desktop app

The server runs on its own with just the standard library:

```bash
python server.py --port 8765 --directory ~/LANFileShare --max-upload-mb 2048
```

The access link is printed to the terminal.

## Settings

Port, shared folder, maximum upload size and appearance can be changed in the app under **Settings**. They are stored in:

| OS | Location |
| --- | --- |
| Windows | `%APPDATA%\LANFileShare\config.json` |
| macOS | `~/Library/Application Support/LANFileShare/config.json` |
| Linux | `~/.config/LANFileShare/config.json` |

The default shared folder is `~/LANFileShare`.

## Security

> [!CAUTION]
> LANFileShare is only intended for private, trustworthy networks. Never use this application in public LANs!

- A new random access token is generated every time the server starts. It is part of the link and QR code, so only people who have them can connect.
- Connections from public internet addresses are rejected.
- The server speaks plain HTTP. Use it on networks you trust.
- Files with a name that already exists are never overwritten; the upload is saved as `name (1).ext`.

## Information

This project is a remake of the original LANFileShare application, which can be found [here](https://github.com/hasderhi/LANFileShare). In contrast to its predecessor, it supports Windows, macOS and Linux. To achieve this, I chose to use Python instead of C# and .NET.

## Author

Annabeth Kisling

[annabeth@tk-dev-software.com](mailto:annabeth@tk-dev-software.com)

[tk-dev-software.com](https://tk-dev-software.com)

