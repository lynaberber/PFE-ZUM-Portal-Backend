from django.core.management.base import BaseCommand
from django.contrib.auth.hashers import make_password


class Command(BaseCommand):
    help = 'Encrypt a password using Django\'s default hasher'

    def add_arguments(self, parser):
        parser.add_argument('password', type=str, help='The password to encrypt')

    def handle(self, *args, **options):
        password = options['password']
        encrypted_password = make_password(password)
        
        self.stdout.write(
            self.style.SUCCESS(f'Password encrypted successfully!')
        )
        self.stdout.write(f'Original password: {password}')
        self.stdout.write(f'Encrypted password: {encrypted_password}')
        self.stdout.write('')
        self.stdout.write('You can now use this encrypted password in your fixtures or database.')
