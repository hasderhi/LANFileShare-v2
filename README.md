<img src="src/assets/icon.png" alt="Logo" width=60>

# LANFileShare v2

Like its predecessor, a really simple, minimal LAN file sharing utility.
All you need are two devices connected to the same network. Start the server, scan the QR code, drop files in the browser.

![Preview image showing the desktop application as well as the web panel](/preview/image.png)

## Run

### Binaries

#### Pre-Builts

I provide pre-built binaries for Linux and Windows through [GitHub Releases](https://github.com/hasderhi/LANFileShare-v2/releases/latest). If you are using a supported operating system and distro, this is the easiest way to run the application.

> [!WARNING]  
> **Please note:** As this is an open-source project developed in my free time, I cannot guarantee signed binaries or provide pre-built executables for every operating system and distribution. If you do not wish to use the provided binaries or require support for a different OS or Linux distribution, please refer to the next section for instructions on building the application from source.

#### Building from source

Building from source requires PyInstaller and is relatively straightforward as well.

1. Make sure PyInstaller is available in your environment. You can install and verify it using:

```bash
pip install pyinstaller
pyinstaller -v
```
2. Run the following command from the `src` directory:

```bash
pyinstaller --onefile --windowed --add-data "assets:assets" --add-data "web:web" --name="LANFileShare" --icon="/assets/icon.png" --hidden-import=PIL._tkinter_finder --collect-all=PIL main.py
```

3. Collect and run your built executable from the `dist` folder. On Linux, you may need to run `chmod +x` first to make it executable.

### Native Python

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

