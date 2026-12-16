# HAL MediaPlayer - Raspberry Pi Networked Media Player with web interface and HTTP / OSC control.

## Releases

You can download the latest configured OS disk image from the website : [https://www.hal-art.io/hal-media-player](https://www.hal-art.io/hal-media-player)

This the fastest way to start working on development, as the player relies on a very specific OS environment and there is no need to recreate this environment from scratch (although you will find instructions to do so below).

## Development environment

The client is in Typescript/Svelte (Vite, Tailwind CSS, shadcn-svelte). The server in Python/Flask.

Build the client with `npm run build` in `packages/client`: the built files land in `packages/server/halmp_server/static`, where the server serves them from.

Node version used : `26.13.1` (use nvm)

You may have to do `nvm alias default 26.13.1` for this node version to be used by VSCode.

Execute in project root, then in folders `packages/client` the following command :
`npm install`

### Development

Use the "launch configuration" in VSCode :

To dev on client and server, use launch configurations `Run client (dev)`, `run server (python)`, et `Chrome (dev client)`.

To dev the client locally on your machine but control the server on a RPi and configure in `.env`in project root : `VITE_LOCAL_DEV_SERVER=0` and `VITE_RASPBERRY_PI_IP` with the IP or hostname of your raspberry pi. You can then use the launch configuration `run client (dev)`.

### Install on a Raspberry Pi

These steps set up a player from a stock Raspberry Pi OS. To use the player, or to develop on it, the [released image](#releases) is faster.

You need a Raspberry Pi 3, 4 or 5 with internet access, and a computer with Node to build the web UI.

#### 1. Flash Raspberry Pi OS

With [Raspberry Pi Imager](https://www.raspberrypi.com/software/), flash **Raspberry Pi OS Lite (64-bit)**, based on Debian 13 "Trixie". In its settings:

- name the user `pi`: the paths in the systemd units depend on it,
- keep the hostname `raspberrypi`, which the install script changes to `halmp`, or choose your own, which it keeps,
- enable SSH,
- enter your Wi-Fi network, for the reason given in step 5.

The Lite version matters: the player draws straight to the screen, without a desktop.

#### 2. Install the packages

On the Raspberry Pi:

```shell
sudo apt update
sudo apt full-upgrade -y
sudo apt install -y git rsync kbd vlc libmagic1t64 hostapd dnsmasq-base
curl -LsSf https://astral.sh/uv/install.sh | sh
```

[uv](https://docs.astral.sh/uv/) creates the Python environments. Nothing is installed with `pip` system-wide, which Debian refuses.

#### 3. Get the code

It has to be in `/home/pi/HAL-MediaPlayer`:

```shell
cd /home/pi
git clone https://github.com/DonGuig/HAL-MediaPlayer.git
```

#### 4. Copy the web UI

The built web UI isn't in the repository. Build it on your computer, from the project root, then copy it to the Raspberry Pi (replace `raspberrypi.local` with its hostname or IP address):

```shell
(cd packages/client && npm install && npm run build)
rsync -a --delete packages/server/halmp_server/static/ pi@raspberrypi.local:HAL-MediaPlayer/packages/server/halmp_server/static/
```

#### 5. Run the install script

On the Raspberry Pi, as the `pi` user (not with `sudo`):

```shell
/home/pi/HAL-MediaPlayer/packages/server/halmp_server/systemd/install_service.sh
sudo reboot
```

> **Run it over Wi-Fi, or with a keyboard and a screen.** The script moves the wired connection to the fixed IP `192.168.1.2`, which cuts an SSH session going through Ethernet.

#### 6. Open the web UI

- **Wired**: `http://192.168.1.2`, from a computer with an address on the same network, like `192.168.1.10` (netmask `255.255.255.0`).
- **Wi-Fi**: if the Raspberry Pi was on a Wi-Fi network during the install, it stays on it: `http://halmp.local`, or the hostname you chose in step 1. Otherwise it starts its own hotspot, `HAL-MediaPlayer-XXXX` (password `halmediaplayer`): join it, then open `http://192.168.4.1`.

If the page doesn't open, look at the service and its log:

```shell
systemctl status halmp
journalctl -u halmp -b
```

#### Update a player

Turn read-only mode off first if it is on, or the update is lost at the next reboot. Give the player internet access (through Wi-Fi, or wired with DHCP). Then run `git pull` on it, and repeat steps 4 and 5. The install script can be run again at any time: it keeps the settings made in the web UI.

### What the install script sets up

`packages/server/halmp_server/systemd/install_service.sh` creates the Python environments and installs the following.

#### Services

| Unit | Role |
| --- | --- |
| `halmp.service` | The server and web UI, on port 80 |
| `halmp-OSCserver.service` | The OSC server, on UDP port 5005 |
| `black_shell.service` | Hides the console behind a black screen once the player has started |
| `halmp-hotspot.service`, `halmp-hotspot-dhcp.service` | The Wi-Fi hotspot, turned on and off by the server |

They run as `pi`, except the last three, which need root. The few commands that the server runs with `sudo` are listed in `halmp.sudoers`, installed as `/etc/sudoers.d/halmp`.

#### Networking

`setup_network.sh`:

- stops cloud-init from managing the network, so Wi-Fi settings entered later in Raspberry Pi Imager for an image of this player won't apply,
- on a new install, changes the hostname `raspberrypi` to `halmp`, the same as a factory reset. Any other hostname is kept,
- sets the Wi-Fi country to `FR` if none is set yet (it can be changed in the web UI),
- creates the single wired profile `eth0` on the fixed IP `192.168.1.2` (netmask `255.255.255.0`), the same as a factory reset, and deletes the other wired profiles. If DHCP is selected in the web UI, the player takes a link-local (169.254.x.x) address when no other address is set.

#### HiFiBerry boards

`setup_boot_config.sh` adds the list of HiFiBerry overlays to `/boot/firmware/config.txt`, all commented. The board is then chosen in the web UI, in Setup.

#### USB drives

The udev rule `99-halmp-usb-mount.rules` mounts each USB partition read-only in `/media/usb-<partition>` (for example `/media/usb-sda1`). There is nothing else to install: FAT32 and exFAT are supported by the kernel.

#### Equalizer

The parametric EQ is our own VLC filter, in `packages/server/halmp_server/vlc_plugin`, because VLC has no parametric EQ that can be adjusted during playback. The script installs what it needs and builds it. Run the script again after changing the filter, or after a VLC upgrade beyond 3.0.x. To only rebuild the filter:

```shell
make -C packages/server/halmp_server/vlc_plugin
sudo systemctl restart halmp
```

Without the built filter (on a Mac, for example), the server works normally and the web UI shows the EQ as not available.

The processing itself is tested without VLC or a Pi: `python3 packages/tests/test_peq.py`.

## Before releasing an image

Everyone who downloads the image can read the whole SD card. Do this last: it removes the accounts used for development.

1. Turn read-only mode off in the web UI if it is on, then do a **factory reset** (System page). It deletes the media file and the known Wi-Fi networks, and puts every setting back to its default, except the Wi-Fi country: check that it is the one you want.

2. Once the player has rebooted, connect **through Ethernet**, as the next step stops the hotspot: `ssh pi@192.168.1.2`.

3. Remove the credentials and personal files:

    ```shell
    # GitHub: saved logins and SSH keys. Also removes the keys that can log in to the Pi
    rm -rf ~/.git-credentials ~/.gitconfig ~/.config/gh ~/.ssh
    # Claude Code
    rm -rf ~/.claude ~/.claude.json* ~/.local/bin/claude ~/.local/share/claude
    # VS Code remote and caches
    rm -rf ~/.vscode-server ~/.cache
    # Development settings of the project
    rm -f ~/HAL-MediaPlayer/.env
    ```

4. Remove the Wi-Fi credentials, and the settings that each player writes for itself when it first starts:

    ```shell
    sudo systemctl stop halmp
    # The hotspot name ends with the MAC address of this Raspberry Pi
    sudo systemctl disable --now halmp-hotspot
    sudo rm -f /etc/hostapd/halmp.conf
    rm -f ~/HAL-MediaPlayer/packages/server/halmp_server/resources/config.json
    # The Wi-Fi network entered in Raspberry Pi Imager
    sudo rm -f /boot/firmware/network-config
    ```

5. Check the result:

    ```shell
    # No Wi-Fi network left, and no netplan file holding one
    nmcli connection show
    sudo ls /etc/NetworkManager/system-connections/ /etc/netplan/
    # Your Wi-Fi name must not be found anywhere: a file holding it can hold the password too
    sudo grep -rl "YOUR_WIFI_NAME" /boot/firmware /etc /var/lib /home/pi
    # No access token in the address of the repository
    git -C ~/HAL-MediaPlayer remote -v
    # The /boot/firmware line has "defaults,noatime", without "ro"
    grep /boot/firmware /etc/fstab
    # Prints halmp, for http://halmp.local
    cat /etc/hostname
    # Needed for the black screen: prints a path
    command -v chvt
    ```

6. Clear the logs and the command history, then shut down:

    ```shell
    sudo rm -f /var/log/cloud-init*.log
    sudo journalctl --rotate && sudo journalctl --vacuum-time=1s
    unset HISTFILE; rm -f ~/.bash_history
    sudo shutdown now
    ```

**Don't start the Raspberry Pi again before copying the SD card**: it would write its own hotspot name and settings back into the image. If it does start, repeat steps 4 to 6.

## TODO
