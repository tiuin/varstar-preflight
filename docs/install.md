# Installing varstar-preflight

This page takes you from nothing installed to a first checked star. You don't need to know Python, but you do type commands in a terminal: copy each line, paste it, and press Enter.

| System | Status |
| --- | --- |
| Linux | Steps tested on Ubuntu 26.04 |
| macOS, Windows | **Not tested yet.** The steps below should work; please [report what happens](https://github.com/tiuin/varstar-preflight/issues), good or bad |

You need Python 3.11 or newer, an internet connection, and about 200 MB of disk space. Everything goes into one folder called `varstar-preflight` in your home folder, so it can't disturb other programs and is easy to remove.

## Linux

1. Open a terminal and check your Python version. It must be 3.11 or newer:

   ```bash
   python3 --version
   ```

2. Create the folder and switch it on ("activate" it):

   ```bash
   python3 -m venv ~/varstar-preflight
   source ~/varstar-preflight/bin/activate
   ```

   If the first line complains about `ensurepip` on Ubuntu or Debian, run `sudo apt install python3-venv` and try it again. After the second line, your prompt starts with `(varstar-preflight)`.

3. Install the tool and check that it runs:

   ```bash
   pip install https://github.com/tiuin/varstar-preflight/archive/refs/tags/v2.0.0.zip
   varstar-preflight --version
   ```

   The last line prints `varstar-preflight 2.0.0`.

Now [check your first star](#your-first-star).

## macOS

1. Install Python from [python.org](https://www.python.org/downloads/). Then open the new Python folder in Applications and double-click `Install Certificates.command`: without it, online checks can fail with a certificate error.
2. Open the Terminal app and follow the [Linux](#linux) steps from step 1. The commands are the same.

## Windows

1. Install Python from [python.org](https://www.python.org/downloads/).
2. Open PowerShell from the Start menu and check the version. It must be 3.11 or newer:

   ```powershell
   py --version
   ```

3. Create the folder and activate it:

   ```powershell
   py -m venv $HOME\varstar-preflight
   & $HOME\varstar-preflight\Scripts\Activate.ps1
   ```

   If Windows says that running scripts is disabled, run the line below and then the second line above again. It allows scripts in this window only:

   ```powershell
   Set-ExecutionPolicy -Scope Process RemoteSigned
   ```

4. Install the tool and check that it runs:

   ```powershell
   pip install https://github.com/tiuin/varstar-preflight/archive/refs/tags/v2.0.0.zip
   varstar-preflight --version
   ```

## Your first star

Try a star whose answer is known. RZ Cassiopeiae is a famous eclipsing binary, so the tool should tell you that it is already in VSX:

```bash
varstar-preflight --ra 42.2313 --dec 69.6343 --survey ASAS-SN --online
```

This takes about a minute, because the tool waits between requests to the public catalogs. It first shows the data providers' terms, then the report. Look for these lines:

- `overall FAIL` at the top. Here that is the right answer, not an error in the tool.
- `FAIL VSX_CROSSMATCH: likely already in VSX`, naming RZ Cas.
- `NOT_CHECKED` for checks that need something you didn't give, such as the period.

Without `--online`, the tool sends nothing and uses only answers it has already saved. That is why a new star shows `NOT_CHECKED` for the catalog checks until you add it.

For your own candidate, put in its position and whatever else you know. The [user guide](guide.md#what-to-give) lists what to give, and explains [the verdicts](guide.md#verdicts) and [each check](guide.md#the-seven-checks). `varstar-preflight --help` lists every option. On Windows, type each command on one line: the `\` at the end of lines in the README's longer examples works only on Linux and macOS.

## Next time

The folder stays installed, but each new terminal window needs it activated again:

- **Linux, macOS:** `source ~/varstar-preflight/bin/activate`
- **Windows:** `& $HOME\varstar-preflight\Scripts\Activate.ps1`

## If something goes wrong

| What you see | What to do |
| --- | --- |
| `varstar-preflight: command not found`, or "not recognized" on Windows | Activate the folder ([Next time](#next-time)) |
| `requires a different Python`, or a version below 3.11 | Install a newer Python, delete the `varstar-preflight` folder and start again |
| `externally-managed-environment` | The folder isn't activated: activate it, then run `pip install` again |
| `NOT_CHECKED` with `OFFLINE_MISS` | Add `--online` |
| `NOT_CHECKED` with `TIMEOUT` or `SERVER_ERROR` | A public catalog isn't answering. Try again in half an hour |
| A certificate error on macOS | Run `Install Certificates.command` ([macOS](#macos), step 1) |
| Anything else | [Open an issue](https://github.com/tiuin/varstar-preflight/issues) with the command you typed and what it printed |

## Updating

The [releases page](https://github.com/tiuin/varstar-preflight/releases) lists the versions, and the [changelog](../CHANGELOG.md) says what you need to know about each. Activate the folder and run the `pip install` line again with the new version number in the address.

## Removing it

Delete the `varstar-preflight` folder in your home folder. Saved catalog answers are in a separate folder, which you can delete too:

- **Linux:** `~/.cache/varstar-preflight`
- **macOS:** `~/Library/Caches/varstar-preflight`
- **Windows:** `%LOCALAPPDATA%\varstar-preflight`
