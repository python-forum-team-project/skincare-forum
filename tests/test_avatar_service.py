import unittest
from io import BytesIO
from unittest.mock import patch
from cloudinary.exceptions import Error
from PIL import Image

from services import avatar_service


AVATAR_URL = 'https://res.cloudinary.com/test/image/upload/avatar-4.jpg'


@patch('services.avatar_service.cloudinary.config')
class ConfigureCloudinary_Should(unittest.TestCase):

    @patch.dict('os.environ', {'CLOUDINARY_CLOUD_NAME': 'test', 'CLOUDINARY_API_KEY': 'test-key',
                               'CLOUDINARY_API_SECRET': 'test-secret'}, clear=True)
    def test_configuresSecureCloudinary_whenCredentialsExist(self, mock_config):
        self.assertTrue(avatar_service.configure_cloudinary())
        mock_config.assert_called_once_with(cloud_name='test', api_key='test-key',
                                           api_secret='test-secret', secure=True)

    @patch.dict('os.environ', {'CLOUDINARY_CLOUD_NAME': 'test'}, clear=True)
    def test_returnsFalse_whenCredentialsAreMissing(self, mock_config):
        self.assertFalse(avatar_service.configure_cloudinary())
        mock_config.assert_not_called()


class PrepareAvatar_Should(unittest.TestCase):

    def test_convertsJpegAndPng_toSquareRgbJpeg(self):
        for image_format in ('JPEG', 'PNG'):
            with self.subTest(image_format=image_format), BytesIO() as file:
                mode = 'RGBA' if image_format == 'PNG' else 'RGB'
                with Image.new(mode, (320, 160)) as image:
                    image.save(file, format=image_format)
                file.seek(0)

                output, error = avatar_service.prepare_avatar(file)

                self.assertIsNone(error)
                self.assertIsNotNone(output)
                with output, Image.open(output) as image:
                    self.assertEqual('JPEG', image.format)
                    self.assertEqual('RGB', image.mode)
                    self.assertEqual((256, 256), image.size)

    def test_rejectsFileOverSizeLimit(self):
        with BytesIO(b'a' * (5 * 1024 * 1024 + 1)) as file:
            self.assertEqual((None, 'too_large'), avatar_service.prepare_avatar(file))

    def test_rejectsInvalidImage(self):
        with BytesIO(b'invalid image') as file:
            self.assertEqual((None, 'invalid_image'), avatar_service.prepare_avatar(file))

    def test_rejectsUnsupportedFormat(self):
        with BytesIO() as file, Image.new('RGB', (32, 32)) as image:
            image.save(file, format='GIF')
            file.seek(0)

            self.assertEqual((None, 'invalid_image'), avatar_service.prepare_avatar(file))

    def test_rejectsImageOverDimensionLimit(self):
        with BytesIO() as file, Image.new('RGB', (4097, 1)) as image:
            image.save(file, format='PNG')
            file.seek(0)

            self.assertEqual((None, 'invalid_image'), avatar_service.prepare_avatar(file))

    def test_rejectsAnimatedPng(self):
        with BytesIO() as file, Image.new('RGB', (32, 32), 'red') as first, Image.new('RGB', (32, 32), 'blue') as second:
            first.save(file, format='PNG', save_all=True, append_images=[second])
            file.seek(0)

            self.assertEqual((None, 'invalid_image'), avatar_service.prepare_avatar(file))


@patch.dict('os.environ', {'CLOUDINARY_AVATAR_PREFIX': 'test'}, clear=True)
@patch('services.avatar_service.read_query')
@patch('services.avatar_service.update_query', return_value=1)
@patch('services.avatar_service.uploader.upload', return_value={'secure_url': AVATAR_URL})
@patch('services.avatar_service.configure_cloudinary', return_value=True)
@patch('services.avatar_service.prepare_avatar')
class SaveAvatar_Should(unittest.TestCase):

    def setUp(self):
        self.file = BytesIO(b'input')
        self.image = BytesIO(b'prepared')
        self.addCleanup(self.file.close)
        self.addCleanup(self.image.close)

    def test_savesSecureUrl_whenUploadSucceeds(self, mock_prepare, mock_config, mock_upload, mock_update, mock_read):
        mock_prepare.return_value = (self.image, None)

        self.assertEqual((AVATAR_URL, None), avatar_service.save_avatar(4, self.file))
        mock_prepare.assert_called_once_with(self.file)
        mock_upload.assert_called_once_with(self.image, resource_type='image', public_id='test/avatar-4',
                                           overwrite=True, invalidate=True, timeout=15)
        self.assertEqual((AVATAR_URL, 4), mock_update.call_args.args[1])
        self.assertIn('is_blocked = FALSE', mock_update.call_args.args[0])
        self.assertTrue(self.image.closed)
        mock_read.assert_not_called()

    def test_savesUrl_forBlockedUserWhenAllowed(self, mock_prepare, mock_config, mock_upload, mock_update, mock_read):
        mock_prepare.return_value = (self.image, None)

        self.assertEqual((AVATAR_URL, None), avatar_service.save_avatar(4, self.file, allow_blocked=True))
        sql, params = mock_update.call_args.args
        self.assertEqual((AVATAR_URL, 4, 'deleted password'), params)
        self.assertIn('password_hash != ?', sql)
        self.assertNotIn('is_blocked', sql)

    def test_returnsUrl_whenSameUrlIsAlreadySavedForBlockedUser(self, mock_prepare, mock_config, mock_upload, mock_update, mock_read):
        mock_prepare.return_value = (self.image, None)
        mock_update.return_value = 0
        mock_read.return_value = [(AVATAR_URL,)]

        self.assertEqual((AVATAR_URL, None), avatar_service.save_avatar(4, self.file, allow_blocked=True))
        sql, params = mock_read.call_args.args
        self.assertEqual((4, 'deleted password'), params)
        self.assertIn('password_hash != ?', sql)
        self.assertNotIn('is_blocked', sql)

    def test_returnsValidationError_beforeUpload(self, mock_prepare, mock_config, mock_upload, mock_update, mock_read):
        mock_prepare.return_value = (None, 'invalid_image')

        self.assertEqual((None, 'invalid_image'), avatar_service.save_avatar(4, self.file))
        mock_config.assert_not_called()
        mock_upload.assert_not_called()
        mock_update.assert_not_called()

    def test_doesNotUpload_whenCloudinaryIsNotConfigured(self, mock_prepare, mock_config, mock_upload, mock_update, mock_read):
        mock_prepare.return_value = (self.image, None)
        mock_config.return_value = False

        self.assertEqual((None, 'not_configured'), avatar_service.save_avatar(4, self.file))
        mock_upload.assert_not_called()
        mock_update.assert_not_called()
        self.assertTrue(self.image.closed)

    def test_doesNotSaveUrl_whenUploadFails(self, mock_prepare, mock_config, mock_upload, mock_update, mock_read):
        mock_prepare.return_value = (self.image, None)
        mock_upload.side_effect = Error('Upload failed')

        self.assertEqual((None, 'upload_failed'), avatar_service.save_avatar(4, self.file))
        mock_update.assert_not_called()
        self.assertTrue(self.image.closed)

    def test_doesNotSaveUrl_whenSecureUrlIsMissing(self, mock_prepare, mock_config, mock_upload, mock_update, mock_read):
        mock_prepare.return_value = (self.image, None)
        mock_upload.return_value = {}

        self.assertEqual((None, 'upload_failed'), avatar_service.save_avatar(4, self.file))
        mock_update.assert_not_called()

    def test_returnsUrl_whenSameUrlIsAlreadySaved(self, mock_prepare, mock_config, mock_upload, mock_update, mock_read):
        mock_prepare.return_value = (self.image, None)
        mock_update.return_value = 0
        mock_read.return_value = [(AVATAR_URL,)]

        self.assertEqual((AVATAR_URL, None), avatar_service.save_avatar(4, self.file))
        self.assertEqual((4,), mock_read.call_args.args[1])

    def test_returnsInactiveUser_whenUpdateAndReadFindNoActiveUser(self, mock_prepare, mock_config, mock_upload, mock_update, mock_read):
        mock_prepare.return_value = (self.image, None)
        mock_update.return_value = 0
        mock_read.return_value = []

        self.assertEqual((None, 'inactive_user'), avatar_service.save_avatar(4, self.file))


@patch.dict('os.environ', {'CLOUDINARY_AVATAR_PREFIX': 'test'}, clear=True)
@patch('services.avatar_service.update_query', return_value=1)
@patch('services.avatar_service.uploader.destroy', return_value={'result': 'ok'})
@patch('services.avatar_service.configure_cloudinary', return_value=True)
@patch('services.avatar_service.read_query', return_value=[(AVATAR_URL,)])
class DeleteAvatar_Should(unittest.TestCase):

    def test_clearsUrl_whenCloudinaryDeletesAvatar(self, mock_read, mock_config, mock_destroy, mock_update):
        self.assertEqual((True, None), avatar_service.delete_avatar(4))
        self.assertEqual((4,), mock_read.call_args.args[1])
        mock_destroy.assert_called_once_with('test/avatar-4', resource_type='image', invalidate=True, timeout=15)
        self.assertEqual((4, AVATAR_URL), mock_update.call_args.args[1])

    def test_clearsUrl_whenAvatarIsAlreadyMissingFromCloudinary(self, mock_read, mock_config, mock_destroy, mock_update):
        mock_destroy.return_value = {'result': 'not found'}

        self.assertEqual((True, None), avatar_service.delete_avatar(4))
        self.assertEqual((4, AVATAR_URL), mock_update.call_args.args[1])

    def test_returnsSuccess_whenUserHasNoAvatar(self, mock_read, mock_config, mock_destroy, mock_update):
        mock_read.return_value = [(None,)]

        self.assertEqual((True, None), avatar_service.delete_avatar(4))
        mock_destroy.assert_not_called()
        mock_update.assert_not_called()

    def test_returnsNotFound_whenUserDoesNotExist(self, mock_read, mock_config, mock_destroy, mock_update):
        mock_read.return_value = []

        self.assertEqual((False, 'not_found'), avatar_service.delete_avatar(4))
        mock_destroy.assert_not_called()
        mock_update.assert_not_called()

    def test_doesNotDelete_whenCloudinaryIsNotConfigured(self, mock_read, mock_config, mock_destroy, mock_update):
        mock_config.return_value = False

        self.assertEqual((False, 'not_configured'), avatar_service.delete_avatar(4))
        mock_destroy.assert_not_called()
        mock_update.assert_not_called()

    def test_keepsUrl_whenCloudinaryRaisesError(self, mock_read, mock_config, mock_destroy, mock_update):
        mock_destroy.side_effect = Error('Delete failed')

        self.assertEqual((False, 'delete_failed'), avatar_service.delete_avatar(4))
        mock_update.assert_not_called()

    def test_keepsUrl_whenCloudinaryRejectsDeletion(self, mock_read, mock_config, mock_destroy, mock_update):
        mock_destroy.return_value = {'result': 'error'}

        self.assertEqual((False, 'delete_failed'), avatar_service.delete_avatar(4))
        mock_update.assert_not_called()

    def test_returnsDeleteFailed_whenUrlHasChanged(self, mock_read, mock_config, mock_destroy, mock_update):
        mock_update.return_value = 0

        self.assertEqual((False, 'delete_failed'), avatar_service.delete_avatar(4))
        self.assertEqual((4, AVATAR_URL), mock_update.call_args.args[1])
