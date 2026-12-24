# Database recovery
The original MongoDB Atlas database was **musicDB**, containing ~114,000 Spotify metadata records according to the project report. It was not saved as a database export in the files available here. No actual music or recordings are included.

- To run with the original data, set the backend's private .env to the original Atlas URI and DB_NAME=musicDB. Do not run setup.py on that database.
- To rebuild from the original Spotify CSV, set the URI and a fresh database name, then execute the setup command in the root README.
- The reconstructed importer accepts the catalog fields used in the original backend. It preserves numeric features and treats track_id as unique (first record wins). It may load fewer rows if the original CSV contains repeated track IDs. This is not proof of the original DB's exact count or contents.
- setup.py creates the five main collections, lock collection, essential indexes, normal views and genre statistics. The popular view threshold of 80 and the exact reconstructed join are illustrative defaults; the original MongoDB view definitions were not available as machine-readable objects. Set --threshold as needed, or restore the actual original dump.
- demo_tracks.csv has 12 synthetic metadata records, not the actual Spotify catalog. It is only for testing in a separate empty database.
- Exact Atlas users/roles, original data, live cluster settings, and server-generated IDs are not recreated. If restoring the original dump, MongoDB Atlas database users must be handled separately by the owner.
- The recovered original report's conceptual fields differ from the final backend's implementation: final user identifiers use BSON _id, display_name/email/version/favorite_count; playlists contain songs (array of track_id strings); favorites and history use BSON user_id references. The reconstructed scripts align with the final backend.

## Export the original database
Install MongoDB Database Tools, then use your actual authorized connection string. Keep credentials private and never commit .env or connection strings.

Example (PowerShell with MONGO_URI already set securely):
    mongodump --uri="$env:MONGO_URI" --db=musicDB --archive=rewind_musicDB.archive.gz --gzip

Restore to a **new dedicated database** using a connection string authorized for that destination:
    mongorestore --uri="$env:MONGO_URI" --archive=rewind_musicDB.archive.gz --gzip --nsFrom="musicDB.*" --nsTo="rewind_restored.*"

Before restoring, confirm the target database is empty and the URI points to the intended cluster. Set DB_NAME=rewind_restored in .env afterwards. Live access and privileges are not verified here. Do not use --drop on the original.
