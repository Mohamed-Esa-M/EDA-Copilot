import smtplib
from email.mime.text import MIMEText
from email.mime.multipart import MIMEMultipart
import os
import logging
from fastapi import HTTPException

logger = logging.getLogger(__name__)

class EmailService:
    @staticmethod
    async def send_password_reset_email(email: str, reset_token: str):
        """Send a password reset email to the user."""
        try:
            # Email configuration
            smtp_host = os.getenv("SMTP_HOST")
            smtp_port = int(os.getenv("SMTP_PORT", 587))
            smtp_user = os.getenv("SMTP_USER")
            smtp_password = os.getenv("SMTP_PASSWORD")
            email_from = os.getenv("SMTP_FROM_EMAIL")
            email_from_name = os.getenv("SMTP_FROM_NAME", "Copilot Auth")
            reset_url = os.getenv("RESET_URL", "http://localhost:5173/auth/reset")

            if not all([smtp_host, smtp_port, smtp_user, smtp_password, email_from]):
                logger.error("Missing SMTP configuration")
                raise HTTPException(
                    status_code=500,
                    detail="Email configuration is incomplete"
                )

            # Create email message
            msg = MIMEMultipart()
            msg["From"] = f"{email_from_name} <{email_from}>"
            msg["To"] = email
            msg["Subject"] = "Password Reset Request"

            # Email body with reset link
            reset_link = f"{reset_url}?token={reset_token}"
            body = f"""
            Hello,

            You requested a password reset. Click the link below to reset your password:
            {reset_link}

            If you did not request this, please ignore this email. The link expires in 1 hour.

            Regards,
            {email_from_name}
            """
            msg.attach(MIMEText(body, "plain"))

            # Connect to SMTP server
            with smtplib.SMTP(smtp_host, smtp_port) as server:
                server.starttls()  # Enable TLS
                server.login(smtp_user, smtp_password)
                server.send_message(msg)
            
            logger.info(f"Password reset email sent to: {email}")
        
        except smtplib.SMTPAuthenticationError:
            logger.error(f"SMTP authentication failed for {smtp_user}")
            raise HTTPException(
                status_code=500,
                detail="SMTP authentication failed. Check your credentials."
            )
        except smtplib.SMTPException as e:
            logger.error(f"SMTP error while sending email to {email}: {e}")
            raise HTTPException(
                status_code=500,
                detail="Failed to send email due to SMTP error"
            )
        except Exception as e:
            logger.error(f"Failed to send email to {email}: {e}")
            raise HTTPException(
                status_code=500,
                detail="Failed to send password reset email"
            )

# Global email service instance
email_service = EmailService()
logger.info("EmailService initialized successfully")