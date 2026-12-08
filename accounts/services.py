import africastalking
from django.conf import settings
from .models import OTPverification


def normalize_kenyan_phone(phone: str) -> str:
    """"Converts 0712345678 or 0112345678 into +254712345678."""
    phone = phone.strip().replace("", "")
    if phone.startswith("0"):
        return("+254" + phone[:1])
    if phone.startswith("254"):
        return "+" + phone
    return phone

def send_patient_otp(raw_phone: str, purpose: str = 'PATIENT_LOGIN') -> OTPverification:
    phone = normalize_kenyan_phone(raw_phone)

    # Invalid previous unused OTPs for this phone & purpose
    OTPverification.objects.filter(phone=phone, purpose=purpose, is_verified=False).delete()

    otp =OTPverification.objects.create(phone=phone, purpose=purpose)
    message = f"Your Hospital Portal verification code is {otp.code}. valid for 3 minutes. Do Not Share."

    if settings.DEBUG:
        # Print to terminal during local testing 
        print(f"[DEV SMS to {phone}]: {message}")
    else:
        africastalking.initialize(settings.AT_USERNAME, settings.AT_API_KEY)
        sms = africastalking.SMS
        sms.semd(message, [phone])

    return otp