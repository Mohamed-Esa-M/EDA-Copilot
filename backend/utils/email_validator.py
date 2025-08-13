import re
import logging
from typing import Optional, Dict

logger = logging.getLogger(__name__)

class EmailValidationError(Exception):
    """Custom exception for email validation errors"""
    pass

class CustomEmailValidator:
    """Custom email validator without external dependencies"""
    
    # RFC 5322 compliant regex (simplified)
    EMAIL_PATTERN = re.compile(
        r'^[a-zA-Z0-9!#$%&\'*+/=?^_`{|}~-]+(?:\.[a-zA-Z0-9!#$%&\'*+/=?^_`{|}~-]+)*'
        r'@(?:[a-zA-Z0-9](?:[a-zA-Z0-9-]*[a-zA-Z0-9])?\.)+[a-zA-Z0-9](?:[a-zA-Z0-9-]*[a-zA-Z0-9])?$'
    )
    
    # Common domains for typo detection
    COMMON_DOMAINS = {
        'gmail.com', 'yahoo.com', 'hotmail.com', 'outlook.com', 
        'aol.com', 'icloud.com', 'protonmail.com'
    }
    
    @classmethod
    def validate_email(cls, email: str, check_domain: bool = False) -> Dict[str, any]:
        """
        Validate email address with comprehensive checks
        
        Args:
            email: Email address to validate
            check_domain: Whether to perform domain existence check
            
        Returns:
            Dict with validation results
        """
        if not email or not isinstance(email, str):
            raise EmailValidationError("Email must be a non-empty string")
        
        email = email.strip().lower()
        
        # Basic format validation
        if not cls.EMAIL_PATTERN.match(email):
            raise EmailValidationError("Invalid email format")
        
        # Split email into local and domain parts
        try:
            local_part, domain_part = email.split('@')
        except ValueError:
            raise EmailValidationError("Email must contain exactly one @ symbol")
        
        # Validate local part
        cls._validate_local_part(local_part)
        
        # Validate domain part
        cls._validate_domain_part(domain_part)
        
        # Optional domain existence check
        domain_exists = True
        if check_domain:
            domain_exists = cls._check_domain_exists(domain_part)
        
        # Check for common typos
        suggested_domain = cls._suggest_domain_correction(domain_part)
        
        return {
            'email': email,
            'local_part': local_part,
            'domain_part': domain_part,
            'is_valid': True,
            'domain_exists': domain_exists,
            'suggested_domain': suggested_domain
        }
    
    @classmethod
    def _validate_local_part(cls, local_part: str) -> None:
        """Validate the local part (before @) of email"""
        if not local_part:
            raise EmailValidationError("Local part cannot be empty")
        
        if len(local_part) > 64:
            raise EmailValidationError("Local part too long (max 64 characters)")
        
        if local_part.startswith('.') or local_part.endswith('.'):
            raise EmailValidationError("Local part cannot start or end with dot")
        
        if '..' in local_part:
            raise EmailValidationError("Local part cannot contain consecutive dots")
    
    @classmethod
    def _validate_domain_part(cls, domain_part: str) -> None:
        """Validate the domain part (after @) of email"""
        if not domain_part:
            raise EmailValidationError("Domain part cannot be empty")
        
        if len(domain_part) > 253:
            raise EmailValidationError("Domain part too long (max 253 characters)")
        
        if domain_part.startswith('.') or domain_part.endswith('.'):
            raise EmailValidationError("Domain cannot start or end with dot")
        
        if '..' in domain_part:
            raise EmailValidationError("Domain cannot contain consecutive dots")
        
        # Check domain has valid TLD
        if '.' not in domain_part:
            raise EmailValidationError("Domain must contain at least one dot")
        
        tld = domain_part.split('.')[-1]
        if len(tld) < 2:
            raise EmailValidationError("Top-level domain too short")
    
    @classmethod
    def _check_domain_exists(cls, domain: str) -> bool:
        """Check if domain exists via DNS lookup (optional)"""
        try:
            import socket
            socket.gethostbyname(domain)
            return True
        except (socket.gaierror, ImportError):
            logger.warning(f"Could not verify domain existence: {domain}")
            return False
    
    @classmethod
    def _suggest_domain_correction(cls, domain: str) -> Optional[str]:
        """Suggest domain correction for common typos"""
        from difflib import get_close_matches
        
        suggestions = get_close_matches(domain, cls.COMMON_DOMAINS, n=1, cutoff=0.6)
        return suggestions[0] if suggestions else None

# Convenience function
def validate_email(email: str, check_domain: bool = False) -> str:
    """Validate email and return normalized version"""
    try:
        result = CustomEmailValidator.validate_email(email, check_domain)
        return result['email']
    except EmailValidationError as e:
        raise ValueError(str(e))
