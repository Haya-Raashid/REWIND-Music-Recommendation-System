// Reference queries reconstructed from the saved reports. Run separately in mongosh.
// Select the intended database first. The following examples are read-only.
db.songs.find({}).limit(10)
db.songs.find({track_genre:"pop"}).sort({popularity:-1}).limit(5)
db.songs.aggregate([{$group:{_id:"$track_genre",averagePopularity:{$avg:"$popularity"}}},{$sort:{averagePopularity:-1}}])
db.songs.getIndexes()
db.songs.find({track_name:"Photograph"}).explain("executionStats")
db.popularSongsView.find().limit(5)
db.playlistSongsView.find().limit(5)
db.genreStatsMaterialized.find().limit(5)
db.getCollectionInfos({name:"popularSongsView"})
