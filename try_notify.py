from app import create_app
from app.models.mixins import utcnow
from app.services import artist_service, notification_service, song_service

app = create_app()
with app.app_context():
    slug = input("Slug of an artist you follow: ").strip()
    title = input("New song title (use a new one each time): ").strip()
    artist = artist_service.get_artist_by_slug(slug)
    song_service.create_song(
        {
            "title": title,
            "release_date": utcnow().date().isoformat(),
            "artists": [{"artist_id": artist.id, "role": "primary"}],
        }
    )
    print(notification_service.generate_notifications())