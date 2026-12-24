// Reconstructed on-demand refresh based on the project's documented $merge.
db.songs.aggregate([
  { $group: { _id: "$track_genre", totalSongs: { $sum: 1 },
      averagePopularity: { $avg: "$popularity" } } },
  { $merge: { into: "genreStatsMaterialized", whenMatched: "replace", whenNotMatched: "insert" } }
])
// $merge does not delete groups that vanished from the source collection.
