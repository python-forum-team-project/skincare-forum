from io import BytesIO
from os import environ
from PIL import Image, ImageOps
import cloudinary
from cloudinary import uploader
from cloudinary.exceptions import Error
from data.database import read_query, update_query


MAX_AVATAR_SIZE = 5 * 1024 * 1024
MAX_IMAGE_DIMENSION = 4096
AVATAR_SIZE = 256

def configure_cloudinary() -> bool:
    cloud_name = environ.get('CLOUDINARY_CLOUD_NAME')
    api_key = environ.get('CLOUDINARY_API_KEY')
    api_secret = environ.get('CLOUDINARY_API_SECRET')

    if not all((cloud_name, api_key, api_secret)):
        return False

    cloudinary.config(cloud_name=cloud_name, api_key=api_key, api_secret=api_secret, secure=True)

    return True


def prepare_avatar(file) -> tuple[BytesIO | None, str | None]:
    content = file.read(MAX_AVATAR_SIZE + 1)

    if len(content) > MAX_AVATAR_SIZE:
        return None, 'too_large'

    try:
        with Image.open(BytesIO(content), formats=('JPEG', 'PNG')) as image:
            if max(image.width, image.height) > MAX_IMAGE_DIMENSION:
                return None, 'invalid_image'

            if getattr(image, 'is_animated', False):
                return None, 'invalid_image'

            image = ImageOps.exif_transpose(image)

            avatar = ImageOps.fit(image.convert('RGB'),
                                  (AVATAR_SIZE, AVATAR_SIZE)
                                  )

            output = BytesIO()
            avatar.save(output, format='JPEG', quality=85)

    except (OSError, ValueError, Image.DecompressionBombError):
        return None, 'invalid_image'

    output.seek(0)

    return output, None

def save_avatar(user_id: int, file, allow_blocked: bool = False) -> tuple[str | None, str | None]:
    image, error = prepare_avatar(file)

    if error is not None:
        return None, error

    prefix = environ.get('CLOUDINARY_AVATAR_PREFIX')

    if not prefix or not configure_cloudinary():
        image.close()
        return None, 'not_configured'

    try:
        result = uploader.upload(image,resource_type='image', public_id=f'{prefix}/avatar-{user_id}', overwrite=True, invalidate=True, timeout=15)

    except Error:
        return None, 'upload_failed'

    finally:
        image.close()

    avatar_url = result.get('secure_url')

    if not avatar_url:
        return None, 'upload_failed'

    if allow_blocked:
        condition = 'password_hash != ?'
        params = (user_id, 'deleted password')
    else:
        condition = 'is_blocked = FALSE'
        params = (user_id,)

    user_avatar = update_query(f'''UPDATE users SET avatar_url = ? WHERE user_id = ? AND {condition};''',
                               (avatar_url, *params))

    if user_avatar == 0:
        rows = read_query(f'''SELECT avatar_url FROM users WHERE user_id = ? AND {condition};''', params)
        if not rows or rows[0][0] != avatar_url:
            return None, 'inactive_user'

    return avatar_url, None


def delete_avatar(user_id: int) -> tuple[bool, str | None]:
    avatar_data = read_query('''SELECT avatar_url FROM users WHERE user_id = ?''',
                             (user_id,)
                             )

    if not avatar_data:
        return False, 'not_found'

    if avatar_data[0][0] is None:
        return True, None

    prefix = environ.get('CLOUDINARY_AVATAR_PREFIX')

    if not prefix or not configure_cloudinary():
        return False, 'not_configured'

    try:
        result = uploader.destroy(f'{prefix}/avatar-{user_id}', resource_type='image', invalidate=True, timeout=15)

    except Error:
        return False, 'delete_failed'

    if result.get('result') not in ('ok', 'not found'):
        return False, 'delete_failed'

    user_avatar = update_query('''UPDATE users SET avatar_url = NULL WHERE user_id = ? AND avatar_url = ?''',
                               (user_id, avatar_data[0][0])
                               )

    if user_avatar == 0:
        return False, 'delete_failed'

    return True, None

