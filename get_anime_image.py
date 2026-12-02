"""Download an official anime picture (AniList / TheTVDB) and print where it was saved.

    python get_anime_image.py "character: Itachi Uchiha"
    python get_anime_image.py "cover: Naruto Shippuden"
    python get_anime_image.py "banner: Naruto Shippuden"
    python get_anime_image.py "episode: Naruto | 1 | 5"        (TheTVDB: needs "tvdb_apikey" in studio_config.json)
    python get_anime_image.py "background: Naruto"            (TheTVDB)
See studio/anime_images.py for details and the copyright note.
"""
import sys

from studio.anime_images import fetch

if __name__ == '__main__':
    if len(sys.argv) < 2:
        sys.exit(__doc__)
    path, source = fetch(' '.join(sys.argv[1:]))
    print(f'{path}   (from {source})')
