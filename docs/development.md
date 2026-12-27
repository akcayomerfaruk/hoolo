# Development

## Running

`start-hoolo.bat` prepares the Python environment and the interface packages the first time, then opens Hoolo. Changes to the interface appear at once; restart Hoolo after changes to the Python code. The development server uses port 5173.

Settings are normally changed in the app. When running from the source code, `.env.example` can be copied to `.env` to set the starting values.

How the checks are run is described in [Testing](testing.md).

## Building the Windows package

The package needs the development tools once:

```powershell
.\.venv\Scripts\python.exe -m pip install -e ".\backend[all,dev]"
```

```powershell
npm.cmd --prefix frontend run package:windows
```

This creates `Hoolo-Setup` and `Hoolo-Portable` in the `release` folder. The script:

1. Checks that Python is the official version from python.org. Modified copies that come with other programs do not work in the package.
2. Builds the Python service, then opens and closes it once.
3. Collects the licenses of the open source packages.
4. Builds the interface and the Windows packages. Nothing is uploaded.

The same package can be built on GitHub by starting the **Windows package** workflow by hand.

## Releasing a version

1. Set the same version in `backend/core/version.py`, `backend/pyproject.toml` and `frontend/package.json`. A test catches a difference.
2. Run all checks, build the package and go through the [manual tests](testing.md#manual-tests).
3. Create a release on GitHub with a tag such as `v1.0.0` and add both files. Hoolo learns about new versions from this page.

**Signing:** Windows shows an "unknown publisher" warning for files that are not signed. Once there is a certificate, `signExecutable` is turned on in `frontend/package.json`; certificate details are never written to the repository. Automatic updates should not be added before the files are signed.
