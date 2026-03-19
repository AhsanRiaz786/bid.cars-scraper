"""
Simplified Configuration for Brute Force Scraper
"""
import os
from dotenv import load_dotenv

load_dotenv()

class Config:
    # ============================================================================
    # DATABASE
    # ============================================================================
    DB_HOST: str = os.getenv('DB_HOST', 'localhost')
    DB_PORT: int = int(os.getenv('DB_PORT', '5432'))
    DB_NAME: str = os.getenv('DB_NAME', 'bidcars')
    DB_USER: str = os.getenv('DB_USER', 'postgres')
    DB_PASSWORD: str = os.getenv('DB_PASSWORD', 'postgres')
    
    # Database connection pool (prevents "too many clients" error)
    DATABASE_MIN_CONNECTIONS: int = int(os.getenv('DATABASE_MIN_CONNECTIONS', '3'))
    DATABASE_MAX_CONNECTIONS: int = int(os.getenv('DATABASE_MAX_CONNECTIONS', '20'))  # Railway free tier max: 20
    
    # Database write queue
    DB_WRITE_WORKERS: int = int(os.getenv('DB_WRITE_WORKERS', '4'))
    DB_WRITE_BATCH_SIZE: int = int(os.getenv('DB_WRITE_BATCH_SIZE', '25'))
    DB_WRITE_FLUSH_INTERVAL: float = float(os.getenv('DB_WRITE_FLUSH_INTERVAL', '1.0'))
    DB_QUEUE_MAXSIZE: int = int(os.getenv('DB_QUEUE_MAXSIZE', '2000'))
    
    # ============================================================================
    # SCRAPING
    # ============================================================================
    CONCURRENCY: int = int(os.getenv('CONCURRENCY', '50'))
    DELAY_BETWEEN_REQUESTS: float = float(os.getenv('DELAY_BETWEEN_REQUESTS', '0.5'))
    RANDOM_DELAY_MIN: float = float(os.getenv('RANDOM_DELAY_MIN', '0.1'))  # Min random delay
    RANDOM_DELAY_MAX: float = float(os.getenv('RANDOM_DELAY_MAX', '0.5'))  # Max random delay
    REQUEST_TIMEOUT: int = int(os.getenv('REQUEST_TIMEOUT', '30'))
    MAX_RETRIES: int = int(os.getenv('MAX_RETRIES', '3'))
    RETRY_DELAY: float = float(os.getenv('RETRY_DELAY', '5.0'))
    
    # Anti-detection
    RANDOMIZE_ORDER: bool = os.getenv('RANDOMIZE_ORDER', 'true').lower() == 'true'  # Randomize scraping order
    ROTATE_USER_AGENTS: bool = os.getenv('ROTATE_USER_AGENTS', 'true').lower() == 'true'  # Rotate user agents
    SESSION_POOL_SIZE: int = int(os.getenv('SESSION_POOL_SIZE', '5'))  # Number of sessions with different proxies (keep low!)
    POOL_REFRESH_INTERVAL: int = int(os.getenv('POOL_REFRESH_INTERVAL', '30'))  # Refresh pool every N requests
    
    # ============================================================================
    # PROXY (for production)
    # ============================================================================
    USE_PROXY: bool = os.getenv('USE_PROXY', 'false').lower() == 'true'
    PROXY_HOST: str = os.getenv('PROXY_HOST', '')
    PROXY_PORT: int = int(os.getenv('PROXY_PORT', '3600'))
    # Proxy user format: 80986603-zone-custom (base) + sessid-RANDOM-sessTime-10 (added per request)
    PROXY_USER: str = os.getenv('PROXY_USER', '')
    PROXY_PASS: str = os.getenv('PROXY_PASS', '')
    
    # ============================================================================
    # SCRAPING RANGE
    # ============================================================================
    START_ID: int = int(os.getenv('START_ID', '1'))
    END_ID: int = int(os.getenv('END_ID', '99999999'))
    
    # ============================================================================
    # RESUME
    # ============================================================================
    ENABLE_RESUME: bool = os.getenv('ENABLE_RESUME', 'true').lower() == 'true'
    CHECKPOINT_INTERVAL: int = int(os.getenv('CHECKPOINT_INTERVAL', '1000'))  # Save progress every N lots
    
    # ============================================================================
    # SMART SKIPPING (for 410 dead zones)
    # ============================================================================
    ENABLE_SMART_SKIP: bool = os.getenv('ENABLE_SMART_SKIP', 'true').lower() == 'true'
    CONSECUTIVE_410_THRESHOLD: int = int(os.getenv('CONSECUTIVE_410_THRESHOLD', '100'))  # Skip after N consecutive 410s
    SKIP_AHEAD_AMOUNT: int = int(os.getenv('SKIP_AHEAD_AMOUNT', '10000'))  # How many IDs to skip
    
    # ============================================================================
    # CIRCUIT BREAKER (stop on proxy failures)
    # ============================================================================
    ENABLE_403_CIRCUIT_BREAKER: bool = os.getenv('ENABLE_403_CIRCUIT_BREAKER', 'true').lower() == 'true'
    CONSECUTIVE_403_THRESHOLD: int = int(os.getenv('CONSECUTIVE_403_THRESHOLD', '1000'))  # Stop after N consecutive 403s
    
    # ============================================================================
    # BROWSER IMPERSONATION
    # ============================================================================
    IMPERSONATE: str = os.getenv('IMPERSONATE', 'chrome')

    BATCH_SIZE: int = int(os.getenv('BATCH_SIZE', '500'))

    @property
    def DATABASE_URL(self) -> str:
        return f"postgresql://{self.DB_USER}:{self.DB_PASSWORD}@{self.DB_HOST}:{self.DB_PORT}/{self.DB_NAME}"
    
    @property
    def PROXY_URL(self) -> str:
        if self.USE_PROXY:
            return f"http://{self.PROXY_USER}:{self.PROXY_PASS}@{self.PROXY_HOST}:{self.PROXY_PORT}"
        return None
