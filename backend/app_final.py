import os
import re
from datetime import datetime, timezone
from uuid import uuid4

import numpy as np
from bson import ObjectId
from bson.decimal128 import Decimal128
from dotenv import load_dotenv
from flask import Flask, jsonify, request
from flask_cors import CORS
from pymongo import MongoClient, ReturnDocument
from pymongo.errors import DuplicateKeyError, PyMongoError
from pymongo.read_concern import ReadConcern
from pymongo.write_concern import WriteConcern
from sklearn.metrics.pairwise import cosine_similarity
from sklearn.preprocessing import StandardScaler

load_dotenv()

app = Flask(__name__)
CORS(app)
# Reject unexpectedly large request bodies before JSON parsing.
app.config["MAX_CONTENT_LENGTH"] = 64 * 1024

client = MongoClient(os.getenv("MONGO_URI"))
db = client[os.getenv("DB_NAME", "musicDB")]

AUDIO_FEATURES = [
    "danceability",
    "energy",
    "speechiness",
    "acousticness",
    "instrumentalness",
    "liveness",
    "valence",
    "tempo"
]

SONG_FIELDS = {
    "_id": 0,
    "track_id": 1,
    "track_name": 1,
    "artists": 1,
    "album_name": 1,
    "track_genre": 1,
    "popularity": 1
}


class FavoriteTransactionError(Exception):
    def __init__(self, message, status):
        super().__init__(message)
        self.status = status


def sync_favorite_count(uid, session):
    # Count actual favorite records, including this transaction's changes.
    count = db.favorites.count_documents({"user_id": uid}, session=session)
    # Advance the user version on each mutation, ensuring concurrent favorite
    # transactions for the same user contend on the same user document.
    result = db.users.update_one(
        {"_id": uid},
        {"$set": {"favorite_count": count}, "$inc": {"version": 1}},
        session=session
    )
    if result.matched_count != 1:
        raise FavoriteTransactionError("User not found", 404)


def valid_object_id(value):
    if not isinstance(value, str) or not ObjectId.is_valid(value):
        return None
    return ObjectId(value)


# Lab 14: accept literal strings, never client-supplied MongoDB query objects.
def clean_text(value, max_length):
    if not isinstance(value, str):
        return None
    value = value.strip()
    if not value or len(value) > max_length:
        return None
    return value


# Lab 13: convert MongoDB values to ordinary JSON for the frontend.
def view_value(value):
    if isinstance(value, ObjectId):
        return str(value)
    if isinstance(value, datetime):
        return value.isoformat()
    if isinstance(value, Decimal128):
        return float(value.to_decimal())
    if isinstance(value, dict):
        return {key: view_value(item) for key, item in value.items()}
    if isinstance(value, list):
        return [view_value(item) for item in value]
    return value


def format_playlist(playlist):
    created_at = playlist.get("created_at")

    return {
        "playlist_id": str(playlist["_id"]),
        "playlist_name": playlist.get("playlist_name", ""),
        "user_id": str(playlist["user_id"]),
        "songs": playlist.get("songs", []),
        "created_at": created_at.isoformat() if created_at else None
    }


def format_activity(record, kind):
    date_field = "added_at" if kind == "favorite" else "played_at"
    timestamp = record.get(date_field)

    song = db.songs.find_one(
        {"track_id": record["track_id"]},
        SONG_FIELDS
    )

    return {
        f"{kind}_id": str(record["_id"]),
        "user_id": str(record["user_id"]),
        "track_id": record["track_id"],
        date_field: timestamp.isoformat() if timestamp else None,
        "song": song
    }


@app.route("/")
def home():
    try:
        client.admin.command("ping")

        return jsonify({
            "message": "Backend connected to MongoDB successfully",
            "database": db.name
        })

    except Exception as e:
        print("MongoDB error:", e)
        return jsonify({"error": "MongoDB connection failed"}), 500


@app.route("/songs")
def get_songs():
    songs = list(db.songs.find({}, SONG_FIELDS).limit(10))
    return jsonify(songs)


@app.route("/search")
def search_songs():
    query = request.args.get("q", "").strip()

    if not query:
        return jsonify([])
    if len(query) > 100:
        return jsonify({"error": "Search query must be 100 characters or fewer"}), 400

    songs = list(db.songs.find(
        {
            "track_name": {
                "$regex": re.escape(query),
                "$options": "i"
            }
        },
        SONG_FIELDS
    ).limit(20))

    return jsonify(songs)


@app.route("/recommend")
def recommend_songs():
    track_id = clean_text(request.args.get("track_id"), 128)

    if not track_id:
        return jsonify({"error": "Track ID required"}), 400

    song = db.songs.find_one({"track_id": track_id})

    if not song:
        return jsonify({"error": "Song not found"}), 404

    candidates = list(db.songs.find({
        "track_genre": song["track_genre"],
        "track_id": {"$ne": track_id}
    }).limit(1000))

    if not candidates:
        return jsonify([])

    all_songs = [song] + candidates

    features = np.array([
        [float(s.get(f) or 0) for f in AUDIO_FEATURES]
        for s in all_songs
    ])

    scaled = StandardScaler().fit_transform(features)

    scores = cosine_similarity(
        scaled[0:1],
        scaled[1:]
    )[0]

    results = []
    seen = {track_id}

    for i in np.argsort(scores)[::-1]:
        candidate = candidates[i]

        if candidate["track_id"] in seen:
            continue

        seen.add(candidate["track_id"])

        results.append({
            "track_id": candidate["track_id"],
            "track_name": candidate["track_name"],
            "artists": candidate["artists"],
            "album_name": candidate.get("album_name", ""),
            "track_genre": candidate["track_genre"],
            "popularity": candidate.get("popularity", 0),
            "similarity": round(float(scores[i]), 3)
        })

        if len(results) == 5:
            break

    return jsonify(results)


@app.route("/users", methods=["GET"])
def get_users():
    users = list(db.users.find(
        {},
        {
            "display_name": 1,
            "email": 1,
            "version": 1,
            "favorite_count": 1
        }
    ))

    results = []

    for user in users:
        results.append({
            "user_id": str(user["_id"]),
            "display_name": user.get("display_name", ""),
            "email": user.get("email", ""),
            "version": user.get("version", 0),
            "favorite_count": user.get("favorite_count")
        })

    return jsonify(results)


@app.route("/users", methods=["POST"])
def create_user():
    data = request.get_json(silent=True)

    if not isinstance(data, dict):
        return jsonify({
            "error": "A JSON body with display_name and email is required"
        }), 400

    display_name = clean_text(data.get("display_name"), 100)
    email = clean_text(data.get("email"), 254)
    if email is not None:
        email = email.lower()

    if not display_name or not email:
        return jsonify({
            "error": "Display name and email are required"
        }), 400

    if re.fullmatch(
        r"[^@\s]+@[^@\s]+\.[^@\s]+",
        email
    ) is None:
        return jsonify({
            "error": "A valid email address is required"
        }), 400

    existing_user = db.users.find_one({
        "email": {
            "$regex": f"^{re.escape(email)}$",
            "$options": "i"
        }
    })

    if existing_user is not None:
        return jsonify({
            "error": "A user with this email already exists"
        }), 409

    user = {
        "display_name": display_name,
        "email": email,
        "favorite_count": 0,
        "version": 0,
        "created_at": datetime.now(timezone.utc)
    }

    try:
        result = db.users.insert_one(user)

    except DuplicateKeyError:
        return jsonify({
            "error": "A user with this email already exists"
        }), 409

    return jsonify({
        "user_id": str(result.inserted_id),
        "display_name": display_name,
        "email": email,
        "version": 0,
        "favorite_count": 0
    }), 201


# Lab 11: optimistic locking. The client must send the version it read.
@app.route("/users/<user_id>", methods=["PATCH"])
def update_user(user_id):
    uid = valid_object_id(user_id)
    data = request.get_json(silent=True)
    if uid is None or not isinstance(data, dict):
        return jsonify({"error": "Valid user ID and JSON object required"}), 400

    name = data.get("display_name")
    version = data.get("version")
    if not isinstance(name, str) or not name.strip() or len(name.strip()) > 100:
        return jsonify({"error": "Valid display_name required"}), 400
    if type(version) is not int or version < 0 or version > 2**63 - 2:
        return jsonify({"error": "A valid integer version is required"}), 400

    # Both checking the version and incrementing it happen in one atomic update.
    updated = db.users.find_one_and_update(
        {"_id": uid, "version": version},
        {"$set": {"display_name": name.strip()}, "$inc": {"version": 1}},
        return_document=ReturnDocument.AFTER
    )
    if updated is None:
        if db.users.find_one({"_id": uid}, {"_id": 1}) is None:
            return jsonify({"error": "User not found"}), 404
        return jsonify({"error": "Version conflict. Refresh the user and try again."}), 409

    return jsonify({
        "user_id": str(updated["_id"]),
        "display_name": updated.get("display_name", ""),
        "email": updated.get("email", ""),
        "version": updated["version"],
        "favorite_count": updated.get("favorite_count")
    })


# Lab 11: pessimistic locking. Every playlist mutation uses the same lock key.
# The existing document_locks TTL index on ts removes abandoned locks.
class PlaylistLockError(Exception):
    pass


def with_playlist_lock(pid, operation):
    key = "playlist:" + str(pid)
    owner = uuid4().hex
    lock = {"_id": key, "document_id": key, "owner": owner,
            "ts": datetime.now(timezone.utc)}
    locks = db.document_locks.with_options(write_concern=WriteConcern("majority"))
    try:
        locks.insert_one(lock)
    except DuplicateKeyError:
        raise PlaylistLockError("Playlist is locked. Try again shortly.")

    try:
        # Fence the mutation with an ownership check inside the transaction.
        # If TTL removes or another process replaces our lock, the write fails.
        def guarded_operation(session):
            result = locks.update_one(
                {"_id": key, "owner": owner},
                {"$currentDate": {"ts": True}}, session=session
            )
            if result.matched_count != 1:
                raise PlaylistLockError("Playlist lock expired. Try again.")
            return operation(session)

        with client.start_session() as session:
            return session.with_transaction(
                guarded_operation,
                read_concern=ReadConcern("snapshot"),
                write_concern=WriteConcern("majority")
            )
    finally:
        # Release only our own lock, even if the mutation fails.
        try:
            locks.delete_one({"_id": key, "owner": owner})
        except PyMongoError:
            app.logger.exception("Playlist lock release failed; TTL will clean it up")


@app.route("/playlists", methods=["GET"])
def get_playlists():
    uid = valid_object_id(request.args.get("user_id", ""))

    if uid is None:
        return jsonify({"error": "Valid user_id required"}), 400

    playlists = list(db.playlists.find({"user_id": uid}))

    results = [format_playlist(p) for p in playlists]

    return jsonify(results)


@app.route("/playlists", methods=["POST"])
def create_playlist():
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        return jsonify({"error": "A JSON object is required"}), 400

    uid = valid_object_id(data.get("user_id", ""))
    name = clean_text(data.get("playlist_name"), 100)

    if uid is None or not name:
        return jsonify({
            "error": "Valid user_id and playlist_name required"
        }), 400

    if db.users.find_one({"_id": uid}) is None:
        return jsonify({"error": "User not found"}), 404

    playlist = {
        "user_id": uid,
        "playlist_name": name,
        "songs": [],
        "created_at": datetime.now(timezone.utc)
    }

    result = db.playlists.insert_one(playlist)

    playlist["_id"] = result.inserted_id

    return jsonify(format_playlist(playlist)), 201


@app.route("/playlists/<playlist_id>/songs", methods=["PATCH"])
def update_playlist_songs(playlist_id):
    pid = valid_object_id(playlist_id)
    if pid is None:
        return jsonify({"error": "Invalid playlist ID"}), 400

    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        return jsonify({"error": "A JSON object is required"}), 400
    track_id = clean_text(data.get("track_id"), 128)
    action = data.get("action")
    if not track_id or not isinstance(action, str) or action not in ("add", "remove"):
        return jsonify({"error": "Valid track_id and action required"}), 400

    if action == "add":
        if db.songs.find_one({"track_id": track_id}) is None:
            return jsonify({"error": "Song not found"}), 404
        update = {"$addToSet": {"songs": track_id}}
    else:
        update = {"$pull": {"songs": track_id}}

    def operation(session):
        return db.playlists.find_one_and_update(
            {"_id": pid}, update, session=session,
            return_document=ReturnDocument.AFTER
        )

    try:
        updated = with_playlist_lock(pid, operation)
    except PlaylistLockError as error:
        return jsonify({"error": str(error)}), 409
    except PyMongoError:
        app.logger.exception("Playlist update failed")
        return jsonify({"error": "Playlist update could not be confirmed"}), 503

    if updated is None:
        return jsonify({"error": "Playlist not found"}), 404
    return jsonify(format_playlist(updated))


@app.route("/playlists/<playlist_id>", methods=["DELETE"])
def delete_playlist(playlist_id):
    pid = valid_object_id(playlist_id)
    if pid is None:
        return jsonify({"error": "Invalid playlist ID"}), 400

    def operation(session):
        return db.playlists.delete_one({"_id": pid}, session=session).deleted_count

    try:
        deleted = with_playlist_lock(pid, operation)
    except PlaylistLockError as error:
        return jsonify({"error": str(error)}), 409
    except PyMongoError:
        app.logger.exception("Playlist deletion failed")
        return jsonify({"error": "Playlist deletion could not be confirmed"}), 503

    if deleted == 0:
        return jsonify({"error": "Playlist not found"}), 404
    return jsonify({"message": "Playlist deleted successfully"})


@app.route("/favorites", methods=["GET"])
def get_favorites():
    uid = valid_object_id(request.args.get("user_id", ""))

    if uid is None:
        return jsonify({"error": "Valid user_id required"}), 400

    favorites = db.favorites.find(
        {"user_id": uid}
    ).sort("added_at", -1)

    results = [
        format_activity(f, "favorite")
        for f in favorites
    ]

    return jsonify(results)


# Lab 10: multi-document transactions for favorites and user counts.
@app.route("/favorites", methods=["POST"])
def add_favorite():
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        return jsonify({"error": "A JSON object is required"}), 400

    uid = valid_object_id(data.get("user_id", ""))
    track_id = clean_text(data.get("track_id"), 128)
    if uid is None or not track_id:
        return jsonify({"error": "Valid user_id and track_id required"}), 400

    def transaction(session):
        if db.users.find_one({"_id": uid}, session=session) is None:
            raise FavoriteTransactionError("User not found", 404)
        if db.songs.find_one({"track_id": track_id}, session=session) is None:
            raise FavoriteTransactionError("Song not found", 404)

        if db.favorites.find_one(
            {"user_id": uid, "track_id": track_id}, session=session
        ):
            raise FavoriteTransactionError("Song already in favorites", 409)

        favorite = {
            "user_id": uid,
            "track_id": track_id,
            "added_at": datetime.now(timezone.utc)
        }
        result = db.favorites.insert_one(favorite, session=session)
        favorite["_id"] = result.inserted_id
        sync_favorite_count(uid, session)
        return favorite

    try:
        with client.start_session() as session:
            favorite = session.with_transaction(
                transaction,
                read_concern=ReadConcern("snapshot"),
                write_concern=WriteConcern("majority")
            )
    except FavoriteTransactionError as error:
        return jsonify({"error": str(error)}), error.status
    except DuplicateKeyError:
        return jsonify({"error": "Song already in favorites"}), 409
    except PyMongoError:
        app.logger.exception("Favorite transaction failed")
        return jsonify({"error": "Favorite transaction could not be confirmed"}), 503

    return jsonify(format_activity(favorite, "favorite")), 201


@app.route("/favorites", methods=["DELETE"])
def remove_favorite():
    uid = valid_object_id(request.args.get("user_id", ""))
    track_id = clean_text(request.args.get("track_id"), 128)

    if uid is None or not track_id:
        return jsonify({"error": "Valid user_id and track_id required"}), 400

    def transaction(session):
        if db.users.find_one({"_id": uid}, session=session) is None:
            raise FavoriteTransactionError("User not found", 404)

        result = db.favorites.delete_one(
            {"user_id": uid, "track_id": track_id}, session=session
        )
        if result.deleted_count == 0:
            raise FavoriteTransactionError("Favorite not found", 404)
        sync_favorite_count(uid, session)

    try:
        with client.start_session() as session:
            session.with_transaction(
                transaction,
                read_concern=ReadConcern("snapshot"),
                write_concern=WriteConcern("majority")
            )
    except FavoriteTransactionError as error:
        return jsonify({"error": str(error)}), error.status
    except PyMongoError:
        app.logger.exception("Favorite removal transaction failed")
        return jsonify({"error": "Favorite removal could not be confirmed"}), 503

    return jsonify({"message": "Favorite removed successfully"})


@app.route("/history", methods=["GET"])
def get_history():
    uid = valid_object_id(request.args.get("user_id", ""))

    if uid is None:
        return jsonify({"error": "Valid user_id required"}), 400

    history = db.listening_history.find(
        {"user_id": uid}
    ).sort("played_at", -1).limit(100)

    results = [
        format_activity(h, "history")
        for h in history
    ]

    return jsonify(results)


@app.route("/history", methods=["POST"])
def add_history():
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        return jsonify({"error": "A JSON object is required"}), 400

    uid = valid_object_id(data.get("user_id", ""))
    track_id = clean_text(data.get("track_id"), 128)

    if uid is None or not track_id:
        return jsonify({
            "error": "Valid user_id and track_id required"
        }), 400

    if db.users.find_one({"_id": uid}) is None:
        return jsonify({"error": "User not found"}), 404

    if db.songs.find_one({"track_id": track_id}) is None:
        return jsonify({"error": "Song not found"}), 404

    record = {
        "user_id": uid,
        "track_id": track_id,
        "played_at": datetime.now(timezone.utc)
    }

    result = db.listening_history.insert_one(record)

    record["_id"] = result.inserted_id

    return jsonify(format_activity(record, "history")), 201


# Lab 13: read existing views; do not create, overwrite or refresh them here.
# Collection/view names, projections, sorting and limits are server-controlled.
def read_view(name, query, projection, limit, sort=None):
    if name not in db.list_collection_names(filter={"name": name}):
        return jsonify({"error": name + " has not been created in musicDB"}), 404
    cursor = db[name].find(query, projection)
    if sort:
        cursor = cursor.sort(sort)
    return jsonify(view_value(list(cursor.limit(limit))))


@app.route("/views/popular-songs")
def popular_songs_view():
    return read_view(
        "popularSongsView", {},
        {"_id": 0, "track_name": 1, "artists": 1,
         "popularity": 1, "track_genre": 1},
        20, [("popularity", -1)]
    )


@app.route("/views/playlist-songs")
def playlist_songs_view():
    # Keep the existing view's field names and nested joined song data.
    return read_view("playlistSongsView", {}, None, 20)


@app.route("/views/genre-stats")
def genre_stats_view():
    return read_view(
        "genreStatsMaterialized", {},
        {"_id": 1, "totalSongs": 1, "averagePopularity": 1},
        150, [("totalSongs", -1)]
    )


@app.errorhandler(PyMongoError)
def database_error(error):
    app.logger.error("Database request failed: %s", type(error).__name__)
    return jsonify({"error": "Database request could not be completed"}), 503


@app.errorhandler(413)
def request_too_large(error):
    return jsonify({"error": "Request body is too large"}), 413


if __name__ == "__main__":
    app.run(debug=False, port=5000, use_reloader=False)
