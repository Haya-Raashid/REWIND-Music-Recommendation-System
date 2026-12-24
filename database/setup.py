"""Reconstructed database bootstrap for a NEW database; not an Atlas export."""
import argparse
import csv
import os
from pathlib import Path
from dotenv import load_dotenv
from pymongo import MongoClient, UpdateOne

ROOT = Path(__file__).resolve().parents[1]
load_dotenv(ROOT / "backend" / ".env")
FIELDS = ("danceability", "energy", "speechiness", "acousticness",
          "instrumentalness", "liveness", "valence", "tempo")
NUM_INTS = ("popularity", "duration_ms", "key", "mode", "time_signature")
NUM_FLOATS = (*FIELDS, "loudness")
TEXT = ("track_id", "track_name", "artists", "album_name", "track_genre")
COLLECTIONS = ("songs", "users", "playlists", "favorites", "listening_history", "document_locks")

def parse(row):
    record = {key: row.get(key, "").strip() for key in TEXT}
    if not record["track_id"] or not record["track_name"] or not record["track_genre"]:
        raise ValueError("Missing track_id, track_name or track_genre")
    for f in NUM_INTS:
        if row.get(f, "").strip():
            record[f] = int(float(row[f]))
    for f in NUM_FLOATS:
        if row.get(f, "").strip():
            record[f] = float(row[f])
    if row.get("explicit", "").strip():
        record["explicit"] = row["explicit"].strip().lower() in ("true","1","yes")
    return record

def load_csv(db, path):
    batch = []
    imported = skipped = 0
    with path.open(encoding="utf-8-sig", newline="") as fh:
        rows = csv.DictReader(fh)
        missing = set(TEXT) - set(rows.fieldnames or [])
        if missing:
            raise ValueError("Missing CSV columns: " + ", ".join(sorted(missing)))
        for row in rows:
            try:
                doc = parse(row)
            except (ValueError, TypeError, AttributeError):
                skipped += 1
                continue
            # Deduplicate by track_id: first record wins when repeated in source.
            batch.append(UpdateOne({"track_id": doc["track_id"]}, {"$setOnInsert": doc}, upsert=True))
            if len(batch) >= 1000:
                imported += db.songs.bulk_write(batch, ordered=True).upserted_count
                batch.clear()
        if batch:
            imported += db.songs.bulk_write(batch, ordered=True).upserted_count
    print(f"Inserted {imported} unique tracks; skipped {skipped} malformed rows.")

def setup(db, threshold):
    for c in COLLECTIONS:
        if c not in db.list_collection_names():
            db.create_collection(c)
    db.songs.create_index("track_id", unique=True)
    for key in ("track_name", "artists", "track_genre"):
        db.songs.create_index([(key, 1)])
    db.songs.create_index([("popularity", -1)])
    db.songs.create_index([("track_genre", 1), ("popularity", -1)])
    db.users.create_index("email", unique=True)
    db.playlists.create_index("user_id")
    db.favorites.create_index([("user_id",1),("track_id",1)], unique=True)
    db.listening_history.create_index([("user_id",1),("played_at",-1)])
    db.document_locks.create_index("document_id", unique=True)
    db.document_locks.create_index("ts", expireAfterSeconds=300)
    names = db.list_collection_names()
    if "popularSongsView" not in names:
        db.command({"create":"popularSongsView","viewOn":"songs","pipeline":[{"$match":{"popularity":{"$gte":threshold}}}]})
    if "playlistSongsView" not in names:
        db.command({"create":"playlistSongsView","viewOn":"playlists","pipeline":[{"$lookup":{"from":"songs","localField":"songs","foreignField":"track_id","as":"songDetails"}}]})

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--csv", type=Path, help="Path to your original Spotify metadata CSV")
    p.add_argument("--demo", action="store_true", help="Use synthetic metadata sample; requires a separate demo DB")
    p.add_argument("--threshold", type=int, default=80, choices=range(0,101), metavar="0..100")
    args=p.parse_args()
    if args.demo and args.csv: p.error("Choose --demo or --csv.")
    uri=os.getenv("MONGO_URI")
    if not uri: p.error("Copy backend/.env.example to backend/.env and set MONGO_URI.")
    dbname=os.getenv("DB_NAME","musicDB")
    if args.demo and dbname=="musicDB": p.error("Set DB_NAME=rewind_demo before using sample records.")
    client=MongoClient(uri,serverSelectionTimeoutMS=7000)
    try:
        db=client[dbname]
        if db.list_collection_names():
            p.error("Target DB must be empty. Use a fresh database or connect the original backend directly to your existing Atlas database.")
        setup(db,args.threshold)
        csvpath=ROOT/"database"/"data"/"demo_tracks.csv" if args.demo else args.csv
        if csvpath: load_csv(db,csvpath)
        list(db.songs.aggregate([{"$group":{"_id":"$track_genre","totalSongs":{"$sum":1},"averagePopularity":{"$avg":"$popularity"}}},{"$merge":{"into":"genreStatsMaterialized","whenMatched":"replace","whenNotMatched":"insert"}}]))
        if "genreStatsMaterialized" not in db.list_collection_names():
            db.create_collection("genreStatsMaterialized")
        print(f"Created reconstructed schema in {dbname}. Song count: {db.songs.count_documents({})}.")
    finally: client.close()

if __name__=="__main__": main()
