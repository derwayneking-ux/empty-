# PyInstaller entry point for Atlas.exe (no console) and atlas-cli.exe (console, for `atlas-cli mcp ...`).
from atlas.launcher import main

if __name__ == "__main__":
    main()
