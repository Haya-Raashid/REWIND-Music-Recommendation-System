# REWIND — Music Recommendation System
Advanced Database Systems (CSC316), COMSATS University Islamabad, Fall 2026
Group 05: Maryam Imran Shah (SP25-BCS-049), Haya Raashid Abbasi (SP25-BCS-032), Bushra Tariq (SP25-BCS-023).

## Recovery status
This archive combines recovered original project files with explicitly identified replacements. It is not a byte-for-byte copy of the original laptop folder.

| Component | Status |
|---|---|
| report/REWIND_Group_05_Formatted_Report.pdf | Original saved final report (30 pages) |
| report/archive/ | Original earlier reports and lab evidence including Word source |
| backend/app_final.py | Original saved final Python Flask source (unaltered) |
| backend/archive/ | Original earlier backend versions (midterm and labs 10–11) |
| docs/ | Original viva handbook and MongoDB command references |
| frontend/ | Newly reconstructed HTML, CSS and JS interface using the saved final API |
| database/ | Newly reconstructed schema, index/view setup, import/refresh scripts and a tiny synthetic metadata sample |
| Original Spotify CSV and Atlas dump | Not recovered; supply your original dataset or connect to your existing cluster |
| MongoDB URI/password | Not included; use your own private .env |

## Run with your existing MongoDB Atlas database (Windows)
1. Extract the ZIP. Open PowerShell in REWIND.
2. Set up the backend:
    ```powershell
    cd backend
    py -m venv .venv
    .\.venv\Scripts\python.exe -m pip install -r requirements.txt
    Copy-Item .env.example .env
    notepad .env
    ```
   Set MONGO_URI to your own original Atlas connection URI and DB_NAME=musicDB. Verify Atlas network access and a suitably authorized database user. Use a replica set or supported sharded cluster; favorites and playlist changes use MongoDB transactions.
3. Start the original backend:
    ```powershell
    .\.venv\Scripts\python.exe app_final.py
    ```
4. Open another PowerShell inside REWIND/frontend:
    ```powershell
    py -m http.server 8080
    ```
5. Open http://127.0.0.1:8080/ in a browser. Backend health: http://127.0.0.1:5000/.

## Rebuild the database if the original is unavailable
Set backend/.env to an authorized MongoDB replica-set connection and a fresh database name. From REWIND/backend after installing requirements:
    .\.venv\Scripts\python.exe ..\database\setup.py --csv "C:\path\to\dataset.csv"

For a separate smoke-test database, use DB_NAME=rewind_demo and instead run:
    .\.venv\Scripts\python.exe ..\database\setup.py --demo

Never use the demo on the real musicDB. See database/README.md for details on restoration and view differences.

## Scope and limitations
The recovered backend supports song browsing/search, feature-based recommendations, profile creation and versioned updates, playlist management, favorite transactions, listening-history logging, and view endpoints. The replacement frontend integrates these routes; it does not stream or play any audio. Logging a listen is a manual database event. The original frontend appearance and code were unavailable.

This is an academic local demo, not a production application: the saved backend uses open CORS, has no verified authentication/authorization and exposes profile data. Keep it on the loopback interface with non-sensitive demo data; do not expose it publicly.

Python and JavaScript syntax were checked. Live Atlas data, credentials and the end-to-end application were not available for integration verification. The historical report describes its own verified and pending lab outcomes; reconstructed files do not change these.
