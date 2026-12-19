import africastalking
from django.conf import settings
from .models import OTPverification


def normalize_kenyan_phone(phone: str) -> str:
    """"Converts 0712345678 or 0112345678 to +254712345678."""
    digits = ''.join(ch for ch in (phone or '') if ch.isdigit())
    if not digits:
        return ''
    if digits.startswith('0') and len(digits) == 10:
        return f'+254{digits[1:]}'
    if digits.startswith('254') and len(digits) == 12:
        return f'+{digits}'
    if len(digits) == 9 and digits[0] in ('7', '1'):
        return f'+254{digits}'
    return (phone or '').strip()

def send_patient_otp(raw_phone: str, purpose: str = 'PATIENT_LOGIN') -> OTPverification:
    phone = normalize_kenyan_phone(raw_phone)

    # Invalid previous unused OTPs for this phone & purpose
    OTPverification.objects.filter(phone=phone, purpose=purpose, is_verified=False).delete()

    otp =OTPverification.objects.create(phone=phone, purpose=purpose)
    message = f"Your Hospital Portal verification code is {otp.code}. valid for 3 minutes. Do Not Share."

    if settings.DEBUG:
        # Print to terminal during local testing 
        print(f"\n[DEV SMS to {phone}]: {message}\n")
    else:
        africastalking.initialize(settings.AT_USERNAME, settings.AT_API_KEY)
        sms = africastalking.SMS
        sms.semd(message, [phone])

    return otp