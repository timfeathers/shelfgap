import xml.etree.ElementTree as ET

from shelfgap.plex import _file_details, _ratings


def test_ratings():
    get = lambda **a: _ratings(ET.Element("Video", a))  # noqa: E731
    assert get(rating="9.4", ratingImage="rottentomatoes://image.rating.ripe", audienceRating="8.6",
               audienceRatingImage="rottentomatoes://image.rating.upright") == [["Rotten Tomatoes", "94%"], ["Rotten Tomatoes audience", "86%"]]
    assert get(audienceRating="8.3", audienceRatingImage="imdb://image.rating") == [["IMDb", "8.3"]]
    assert get(rating="7") == [["Rating", "7.0"]] and get() == []


def test_files():
    el = ET.fromstring('<Video><Media videoResolution="1080" videoCodec="hevc" audioCodec="eac3" audioChannels="6"><Part file="/a.mkv" size="5">'
                       '<Stream streamType="1"/><Stream streamType="2" language="English"/><Stream streamType="2" language="English"/>'
                       '<Stream streamType="3" language="Dutch"/></Part></Media></Video>')
    assert _file_details(el) == [{"path": "/a.mkv", "size": 5, "resolution": "1080", "video": "hevc", "audio": "eac3", "channels": 6,
                                  "spoken": ["English"], "subtitles": ["Dutch"]}]
