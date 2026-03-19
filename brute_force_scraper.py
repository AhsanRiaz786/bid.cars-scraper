import asyncio
import random
import string
import time
from typing import Optional, Dict, List
from collections import defaultdict
import asyncpg
from curl_cffi.requests import AsyncSession
import logging

# Configure logging
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s [%(levelname)s] %(message)s',
    datefmt='%Y-%m-%d %H:%M:%S',
    handlers=[
        logging.StreamHandler(),
        logging.FileHandler('scraper.log', mode='a')
    ]
)

logger = logging.getLogger(__name__)

# User agents pool
USER_AGENTS = [
    'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36',
    'Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36',
    'Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36',
]


class BruteForceScraper:
    """Simple brute force scraper - goes through every ID sequentially"""
    
    def __init__(self, config, parser, monitor):
        self.config = config
        self.parser = parser
        self.monitor = monitor
        
        # Database
        self.db_pool: Optional[asyncpg.Pool] = None
        self.db_queue: asyncio.Queue = asyncio.Queue(maxsize=self.config.DB_QUEUE_MAXSIZE)
        self.db_writer_tasks: List[asyncio.Task] = []
        
        # State tracking
        self.current_position: Dict[str, int] = {'0': config.START_ID, '1': config.START_ID}
        
        # Smart skipping for 410 dead zones
        self.consecutive_410s: Dict[str, int] = {'0': 0, '1': 0}
        self.total_skipped: Dict[str, int] = {'0': 0, '1': 0}
        
        # Circuit breaker for 403 errors
        self.consecutive_403s: Dict[str, int] = {'0': 0, '1': 0}
        self.warned_403_threshold: Dict[str, bool] = {'0': False, '1': False}
        
        # Shutdown flag
        self.shutdown_flag = False
        
        # Performance tracking
        self.timing_stats: Dict[str, List[float]] = defaultdict(list)
        self.SLOW_REQUEST_THRESHOLD = 15.0
    
    async def init_db(self):
        """Initialize database connection pool"""
        logger.info("=" * 80)
        logger.info("🔌 CONNECTING TO DATABASE")
        logger.info("=" * 80)
        logger.info(f"   Host: {self.config.DB_HOST}")
        logger.info(f"   Port: {self.config.DB_PORT}")
        logger.info(f"   Database: {self.config.DB_NAME}")
        logger.info(f"   User: {self.config.DB_USER}")
        
        try:
            self.db_pool = await asyncpg.create_pool(
                host=self.config.DB_HOST,
                port=self.config.DB_PORT,
                database=self.config.DB_NAME,
                user=self.config.DB_USER,
                password=self.config.DB_PASSWORD,
                min_size=self.config.DATABASE_MIN_CONNECTIONS,
                max_size=self.config.DATABASE_MAX_CONNECTIONS,
                command_timeout=60
            )
            logger.info(
                "✅ Database pool created "
                f"({self.config.DATABASE_MIN_CONNECTIONS}-"
                f"{self.config.DATABASE_MAX_CONNECTIONS} connections)"
            )
            
            # Test connection and get current count
            async with self.db_pool.acquire() as conn:
                total_records = await conn.fetchval("SELECT COUNT(*) FROM auctions")
                logger.info(f"📊 Current records in database: {total_records:,}")
                
                # Check table structure
                tables = await conn.fetch("""
                    SELECT table_name FROM information_schema.tables 
                    WHERE table_schema = 'public'
                """)
                logger.info(f"📋 Available tables: {', '.join([t['table_name'] for t in tables])}")
            
        except Exception as e:
            logger.error(f"❌ DATABASE CONNECTION FAILED!")
            logger.error(f"   Error Type: {type(e).__name__}")
            logger.error(f"   Error Message: {str(e)}")
            raise
        
        # Load last checkpoint if resume enabled
        if self.config.ENABLE_RESUME:
            await self.load_checkpoint()
        
        logger.info("✅ Database initialized successfully")
        logger.info("=" * 80)
        logger.info("")
    
    async def load_checkpoint(self):
        """Load last position from checkpoint table"""
        logger.info("🔍 Loading checkpoint data...")
        
        async with self.db_pool.acquire() as conn:
            # Create checkpoint table if not exists
            await conn.execute("""
                CREATE TABLE IF NOT EXISTS scraper_checkpoint (
                    prefix VARCHAR(1) PRIMARY KEY,
                    last_id BIGINT NOT NULL,
                    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                )
            """)
            
            # Load positions
            rows = await conn.fetch("SELECT prefix, last_id FROM scraper_checkpoint")
            
            if rows:
                for row in rows:
                    prefix = row['prefix']
                    last_id = row['last_id']
                    self.current_position[prefix] = last_id
                    auction_name = "IAAI" if prefix == '0' else "CoPart"
                    logger.info(f"   ✓ {auction_name} (prefix {prefix}): Resume from ID {last_id:,}")
            else:
                logger.info("   No checkpoint found - starting from beginning")
    
    async def save_checkpoint(self, prefix: str, lot_id: int):
        """Save current position to database"""
        try:
            async with self.db_pool.acquire() as conn:
                await conn.execute("""
                    INSERT INTO scraper_checkpoint (prefix, last_id, updated_at)
                    VALUES ($1, $2, NOW())
                    ON CONFLICT (prefix) DO UPDATE SET
                        last_id = $2,
                        updated_at = NOW()
                """, prefix, lot_id)
            logger.info(f"💾 Checkpoint saved: {prefix}-{lot_id:,}")
        except Exception as e:
            logger.error(f"❌ Failed to save checkpoint: {e}")
    
    def get_proxy_config(self) -> Optional[str]:
        """Generate a random proxy session for every request"""
        if not self.config.USE_PROXY:
            return None
        
        session_id = ''.join(random.choices(string.ascii_lowercase + string.digits, k=8))
        proxy_user = f"{self.config.PROXY_USER}-sessid-{session_id}-sessTime-1"
        proxy_url = f"http://{proxy_user}:{self.config.PROXY_PASS}@{self.config.PROXY_HOST}:{self.config.PROXY_PORT}"
        return proxy_url
    
    def get_random_user_agent(self) -> str:
        """Get a random user agent from the pool"""
        return random.choice(USER_AGENTS)
    
    def get_random_delay(self) -> float:
        """Get a random delay between min and max"""
        return random.uniform(self.config.RANDOM_DELAY_MIN, self.config.RANDOM_DELAY_MAX)
    
    def get_random_referrer(self) -> str:
        """Get a random referrer to look more human"""
        referrers = [
            'https://www.google.com/',
            'https://bid.cars/',
            'https://bid.cars/en/',
            '',
        ]
        return random.choice(referrers)
    
    async def fetch_and_parse(self, prefix: str, lot_id: int):
        """Fetch and parse a single lot using Session-Per-Request pattern"""
        url = f"https://bid.cars/en/lot/{prefix}-{lot_id}"
        TIMEOUT = 10
        
        logger.info(f"🎯 Starting fetch: {prefix}-{lot_id}")
        
        for attempt in range(self.config.MAX_RETRIES):
            # Generate fresh proxy
            proxy_url = self.get_proxy_config()
            proxies = {"http": proxy_url, "https": proxy_url} if proxy_url else None
            
            # Build headers
            headers = {}
            if self.config.ROTATE_USER_AGENTS:
                headers['User-Agent'] = self.get_random_user_agent()
            else:
                headers['User-Agent'] = USER_AGENTS[0]
            
            referrer = self.get_random_referrer()
            if referrer:
                headers['Referer'] = referrer
            
            headers['Accept'] = 'text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8'
            headers['Accept-Language'] = 'en-US,en;q=0.9'
            headers['DNT'] = '1'
            headers['Upgrade-Insecure-Requests'] = '1'
            
            try:
                logger.info(f"🌐 {prefix}-{lot_id}: Fetching (attempt {attempt+1}/{self.config.MAX_RETRIES})")
                
                request_start_time = time.time()
                async with AsyncSession(
                    impersonate=self.config.IMPERSONATE,
                    proxies=proxies,
                    timeout=TIMEOUT
                ) as session:
                    r = await session.get(url, headers=headers)
                    
                    request_duration = time.time() - request_start_time
                    self.timing_stats['HTTP_REQUEST'].append(request_duration)
                    
                    logger.info(f"📥 {prefix}-{lot_id}: HTTP {r.status_code} ({request_duration:.2f}s)")
                    
                    # Success 200
                    if r.status_code == 200:
                        if self.consecutive_403s[prefix] > 0:
                            logger.info(f"✅ {prefix}-{lot_id}: 403 counter reset (was {self.consecutive_403s[prefix]})")
                            self.consecutive_403s[prefix] = 0
                            self.warned_403_threshold[prefix] = False
                        
                        # Parse HTML
                        logger.info(f"📄 {prefix}-{lot_id}: Parsing HTML...")
                        parse_start_time = time.time()
                        data = self.parser.parse(r.text, lot_id, prefix)
                        parse_duration = time.time() - parse_start_time
                        self.timing_stats['PARSE'].append(parse_duration)
                        
                        if not data:
                            logger.warning(f"⚠️  {prefix}-{lot_id}: Parser returned no data")
                            return None
                        
                        logger.info(f"✅ {prefix}-{lot_id}: Parsed successfully ({parse_duration:.2f}s) - {data.get('year')} {data.get('make')} {data.get('model')}")
                        return data
                    
                    # Handle 410 Gone (Archived)
                    if r.status_code == 410:
                        logger.info(f"⏭️  {prefix}-{lot_id}: Archived (410)")
                        self.consecutive_403s[prefix] = 0
                        return '410'
                    
                    # Handle 404/302 (Not Found)
                    if r.status_code in [404, 302]:
                        logger.info(f"⏭️  {prefix}-{lot_id}: Not found ({r.status_code})")
                        self.consecutive_403s[prefix] = 0
                        return None
                    
                    # Handle 403 (Blocked) or 429 (Rate Limit)
                    if r.status_code in [403, 429]:
                        if r.status_code == 403:
                            self.consecutive_403s[prefix] += 1
                            logger.warning(f"⚠️  {prefix}-{lot_id}: HTTP 403 BLOCKED (attempt {attempt+1}/{self.config.MAX_RETRIES}) - Consecutive: {self.consecutive_403s[prefix]}")
                            
                            # Circuit breaker
                            if self.config.ENABLE_403_CIRCUIT_BREAKER:
                                halfway = self.config.CONSECUTIVE_403_THRESHOLD // 2
                                if self.consecutive_403s[prefix] == halfway and not self.warned_403_threshold[prefix]:
                                    logger.warning("")
                                    logger.warning("=" * 80)
                                    logger.warning(f"⚠️  WARNING: {halfway} consecutive 403 errors for prefix {prefix}!")
                                    logger.warning("   Proxies may be getting blocked")
                                    logger.warning(f"   Will stop at {self.config.CONSECUTIVE_403_THRESHOLD} to prevent data loss")
                                    logger.warning("=" * 80)
                                    logger.warning("")
                                    self.warned_403_threshold[prefix] = True
                                
                                if self.consecutive_403s[prefix] >= self.config.CONSECUTIVE_403_THRESHOLD:
                                    logger.error("")
                                    logger.error("=" * 80)
                                    logger.error(f"🚨 CRITICAL: {self.config.CONSECUTIVE_403_THRESHOLD} CONSECUTIVE 403 ERRORS!")
                                    logger.error(f"   Prefix: {prefix}")
                                    logger.error("   Proxies are completely blocked!")
                                    logger.error("   STOPPING SCRAPER to prevent data loss")
                                    logger.error(f"   Last position saved: {prefix}-{self.current_position[prefix]:,}")
                                    logger.error("=" * 80)
                                    logger.error("")
                                    self.shutdown_flag = True
                                    return None
                        else:
                            logger.warning(f"⚠️  {prefix}-{lot_id}: Rate limited (429) on attempt {attempt+1}")
                        
                        continue
                    
                    # Other status codes
                    logger.warning(f"⚠️  {prefix}-{lot_id}: Unexpected HTTP {r.status_code}")
                    return None
            
            except asyncio.TimeoutError:
                logger.warning(f"⏱️  {prefix}-{lot_id}: Timeout after {TIMEOUT}s (attempt {attempt+1}/{self.config.MAX_RETRIES})")
                continue
            except Exception as e:
                logger.error(f"❌ {prefix}-{lot_id}: Request error - {type(e).__name__}: {str(e)}")
                continue
            
            await asyncio.sleep(0.1)
        
        # All retries failed
        logger.error(f"❌ {prefix}-{lot_id}: FAILED after {self.config.MAX_RETRIES} attempts")
        return None
    
    async def save_to_db(self, data: dict):
        """Save parsed data to database"""
        lot_id = data.get('lot_id', 'unknown')
        
        try:
            logger.info(f"💾 {lot_id}: Saving to database...")
            
            async with self.db_pool.acquire() as conn:
                async with conn.transaction():
                    await self._save_to_db_with_conn(data, conn)
        
        except asyncpg.exceptions.UniqueViolationError as e:
            logger.warning(f"⚠️  {lot_id}: Duplicate entry (already exists in database)")
            raise
        except asyncpg.exceptions.PostgresError as e:
            logger.error(f"❌ {lot_id}: PostgreSQL error - {type(e).__name__}")
            logger.error(f"   SQL State: {e.sqlstate if hasattr(e, 'sqlstate') else 'N/A'}")
            logger.error(f"   Message: {str(e)}")
            raise
        except Exception as e:
            logger.error(f"❌ {lot_id}: Unexpected database error - {type(e).__name__}: {str(e)}")
            logger.error(f"   Data keys present: {list(data.keys())}")
            raise

    async def _save_to_db_with_conn(self, data: dict, conn: asyncpg.Connection):
        """Save parsed data using an existing connection"""
        lot_id = data.get('lot_id', 'unknown')
        # Insert main car record
        await conn.execute("""
            INSERT INTO auctions (
                lot_id, auction, url, title, vin, odometer, primary_damage,
                secondary_damage, estimate_repair_cost, actual_cash_value,
                year, make, model, body_style, exterior_color, engine, transmission,
                drive_line_type, fuel_type, keys_available, sale_date, location, seller,
                status, loss, condition, final_bid, interior_color, series,
                shipping_from, sale_document, restraint_system, cylinders, auction_date
            ) VALUES ($1, $2, $3, $4, $5, $6, $7, $8, $9, $10, $11, $12, $13, $14, $15, $16, $17, $18, $19, $20, $21, $22, $23, $24, $25, $26, $27, $28, $29, $30, $31, $32, $33, $34)
            ON CONFLICT (lot_id) DO UPDATE SET
                auction = $2, url = $3, title = $4, vin = $5, odometer = $6,
                primary_damage = $7, secondary_damage = $8, estimate_repair_cost = $9,
                actual_cash_value = $10, year = $11, make = $12, model = $13,
                body_style = $14, exterior_color = $15, engine = $16, transmission = $17,
                drive_line_type = $18, fuel_type = $19, keys_available = $20, sale_date = $21,
                location = $22, seller = $23, status = $24, loss = $25, condition = $26,
                final_bid = $27, interior_color = $28, series = $29, shipping_from = $30,
                sale_document = $31, restraint_system = $32, cylinders = $33,
                auction_date = $34, updated_at = NOW()
        """,
            data['lot_id'], data['auction'], data['url'], data.get('title'),
            data.get('vin'), data.get('odometer'), data.get('primary_damage'),
            data.get('secondary_damage'), data.get('estimate_repair_cost'),
            data.get('actual_cash_value'), data.get('year'), data.get('make'),
            data.get('model'), data.get('body_style'), data.get('exterior_color'),
            data.get('engine'), data.get('transmission'), data.get('drive_line_type'),
            data.get('fuel_type'), data.get('keys_available'), data.get('sale_date'),
            data.get('location'), data.get('seller'), data.get('status'),
            data.get('loss'), data.get('condition'), data.get('final_bid'),
            data.get('interior_color'), data.get('series'), data.get('shipping_from'),
            data.get('sale_document'), data.get('restraint_system'),
            data.get('cylinders'), data.get('auction_date')
        )
        
        logger.info(f"✅ {lot_id}: Main record saved - {data.get('year')} {data.get('make')} {data.get('model')}")
        
        # Delete old photos
        await conn.execute("DELETE FROM car_photos WHERE lot_id = $1", data['lot_id'])
        
        # Insert photos
        if data.get('photo_urls'):
            photo_count = len(data['photo_urls'])
            await conn.executemany(
                "INSERT INTO car_photos (lot_id, url, photo_number) VALUES ($1, $2, $3) ON CONFLICT (lot_id, url) DO NOTHING",
                [(data['lot_id'], url, idx) for idx, url in enumerate(data['photo_urls'], 1)]
            )
            logger.info(f"📸 {lot_id}: Saved {photo_count} photos")
        else:
            logger.info(f"📸 {lot_id}: No photos to save")

    async def db_writer(self, worker_id: int):
        """Batch writes to the database to reduce connection contention."""
        batch_size = self.config.DB_WRITE_BATCH_SIZE
        flush_interval = self.config.DB_WRITE_FLUSH_INTERVAL
        
        while True:
            try:
                item = await self.db_queue.get()
            except asyncio.CancelledError:
                break
            
            if item is None:
                self.db_queue.task_done()
                break
            
            batch = [item]
            stop_after_batch = False
            batch_start = time.monotonic()
            
            while len(batch) < batch_size:
                timeout = flush_interval - (time.monotonic() - batch_start)
                if timeout <= 0:
                    break
                try:
                    next_item = await asyncio.wait_for(self.db_queue.get(), timeout=timeout)
                except asyncio.TimeoutError:
                    break
                
                if next_item is None:
                    self.db_queue.task_done()
                    stop_after_batch = True
                    break
                
                batch.append(next_item)
            
            try:
                async with self.db_pool.acquire() as conn:
                    for entry in batch:
                        data = entry['data']
                        lot_key = entry['lot_key']
                        try:
                            async with conn.transaction():
                                await self._save_to_db_with_conn(data, conn)
                            self.monitor.record_success(lot_key)
                        except Exception as e:
                            logger.error(
                                f"❌ {lot_key}: DB save failed - "
                                f"{type(e).__name__}: {str(e)}"
                            )
                            self.monitor.record_failure(lot_key, 'db')
            finally:
                for _ in batch:
                    self.db_queue.task_done()
            
            if stop_after_batch:
                break
    
    async def scrape_lot(self, prefix: str, lot_id: int):
        """Scrape a single lot (called by workers from queue)"""
        logger.info("")
        logger.info(f"{'='*60}")
        logger.info(f"🎯 PROCESSING LOT: {prefix}-{lot_id}")
        logger.info(f"{'='*60}")
        
        # Fetch and parse
        data = await self.fetch_and_parse(prefix, lot_id)
        
        if data == '410':
            logger.info(f"📦 {prefix}-{lot_id}: Archived (410) - SKIPPED")
            logger.info(f"{'='*60}")
            return '410'
        elif data:
            # Valid data - save to database
            try:
                await self.db_queue.put({'data': data, 'lot_key': f"{prefix}-{lot_id}"})
                logger.info(f"✅ {prefix}-{lot_id}: Queued for DB write")
                logger.info(f"{'='*60}")
                logger.info("")
                return 'queued'
            except Exception as e:
                logger.error(f"❌ {prefix}-{lot_id}: Queueing failed - {type(e).__name__}: {str(e)}")
                self.monitor.record_failure(f"{prefix}-{lot_id}", 'db')
                logger.info(f"{'='*60}")
                logger.info("")
                return None
        else:
            logger.warning(f"⚠️  {prefix}-{lot_id}: No data returned - SKIPPED")
            logger.info(f"{'='*60}")
            logger.info("")
            return None
    
    async def worker(self, queue: asyncio.Queue, prefix: str):
        """Worker that pulls from queue and scrapes continuously"""
        while not self.shutdown_flag:
            try:
                lot_id = await queue.get()
                
                try:
                    result = await self.scrape_lot(prefix, lot_id)
                    
                    # Track 410s for smart skip
                    if self.config.ENABLE_SMART_SKIP:
                        if result == '410':
                            self.consecutive_410s[prefix] += 1
                        elif result in ['success', 'queued']:
                            self.consecutive_410s[prefix] = 0
                
                except Exception as e:
                    logger.error(f"❌ Worker error on {prefix}-{lot_id}: {type(e).__name__}: {str(e)}")
                finally:
                    queue.task_done()
            
            except asyncio.CancelledError:
                break
            except Exception as e:
                logger.error(f"❌ Critical worker crash: {e}")
                await asyncio.sleep(1)
    
    async def scrape_range(self, prefix: str):
        """Scrape all IDs for a given prefix using Queue-based pattern"""
        auction_name = "IAAI" if prefix == '0' else "CoPart"
        start_id = self.current_position[prefix]
        end_id = self.config.END_ID
        
        logger.info("")
        logger.info("=" * 80)
        logger.info(f"🚀 SCRAPING {auction_name} (prefix: {prefix})")
        logger.info("=" * 80)
        logger.info(f"   Range: {start_id:,} → {end_id:,}")
        logger.info(f"   Workers: {self.config.CONCURRENCY}")
        logger.info(f"   Mode: Queue-based producer-consumer")
        logger.info("=" * 80)
        logger.info("")
        
        # Create queue
        queue = asyncio.Queue(maxsize=self.config.CONCURRENCY * 10)
        
        # Start workers
        workers = []
        for i in range(self.config.CONCURRENCY):
            w = asyncio.create_task(self.worker(queue, prefix))
            workers.append(w)
            logger.info(f"✓ Worker {i+1} started")
        
        logger.info("")
        
        # Producer loop
        current_id = start_id
        last_checkpoint_id = start_id
        last_checkpoint_time = time.time()
        last_log_time = time.time()
        
        try:
            while current_id <= end_id and not self.shutdown_flag:
                # Smart skip check
                if self.config.ENABLE_SMART_SKIP:
                    if self.consecutive_410s[prefix] >= self.config.CONSECUTIVE_410_THRESHOLD:
                        skip_amount = self.config.SKIP_AHEAD_AMOUNT
                        old_id = current_id
                        current_id += skip_amount
                        self.total_skipped[prefix] += skip_amount
                        self.consecutive_410s[prefix] = 0
                        
                        logger.info("")
                        logger.info("=" * 80)
                        logger.info(f"⚡ SMART SKIP TRIGGERED")
                        logger.info(f"   {self.config.CONSECUTIVE_410_THRESHOLD} consecutive 410s detected")
                        logger.info(f"   Skipping: {prefix}-{old_id:,} → {prefix}-{current_id:,} (+{skip_amount:,})")
                        logger.info(f"   Total skipped: {self.total_skipped[prefix]:,}")
                        logger.info("=" * 80)
                        logger.info("")
                        continue
                
                # Randomize order if enabled
                if self.config.RANDOMIZE_ORDER and random.random() < 0.1:
                    if current_id + 100 <= end_id:
                        current_id += random.randint(1, 100)
                
                # Put ID in queue
                await queue.put(current_id)
                current_id += 1
                
                # Periodic status logging (every 10 seconds)
                if time.time() - last_log_time > 10:
                    stats = self.monitor.get_stats()
                    queue_size = queue.qsize()
                    
                    logger.info("")
                    logger.info("=" * 80)
                    logger.info(f"📊 STATUS UPDATE - {auction_name} (prefix {prefix})")
                    logger.info("=" * 80)
                    logger.info(f"   Current Position: {prefix}-{current_id:,}")
                    logger.info(f"   Progress: {((current_id - start_id) / (end_id - start_id) * 100):.1f}%")
                    logger.info(f"   Queue Size: {queue_size}")
                    logger.info(f"   Success: {stats['successful']:,} | Failed: {stats['failed']:,}")
                    logger.info(f"   Success Rate: {stats['success_rate']:.1f}%")
                    logger.info(f"   Speed: {stats['requests_per_second']:.2f} req/s")
                    logger.info(f"   403 Errors: {self.consecutive_403s[prefix]}")
                    
                    if self.total_skipped[prefix] > 0:
                        logger.info(f"   Skipped (410s): {self.total_skipped[prefix]:,}")
                    
                    # Check database health
                    try:
                        async with self.db_pool.acquire() as conn:
                            recent_count = await conn.fetchval("""
                                SELECT COUNT(*) FROM auctions 
                                WHERE created_at > NOW() - INTERVAL '1 minute'
                            """)
                            total_count = await conn.fetchval("SELECT COUNT(*) FROM auctions")
                            logger.info(f"   📝 Records added (last 1 min): {recent_count}")
                            logger.info(f"   📊 Total records in DB: {total_count:,}")
                    except Exception as e:
                        logger.error(f"   ⚠️  Could not check DB status: {e}")
                    
                    logger.info("=" * 80)
                    logger.info("")
                    
                    self.timing_stats.clear()
                    last_log_time = time.time()
                
                # Checkpoint periodically (every 60 seconds)
                if time.time() - last_checkpoint_time > 60:
                    safe_checkpoint_id = max(start_id, current_id - queue.qsize() - 100)
                    await self.save_checkpoint(prefix, safe_checkpoint_id)
                    self.current_position[prefix] = safe_checkpoint_id
                    last_checkpoint_id = current_id
                    last_checkpoint_time = time.time()
            
            # Wait for queue to drain
            if not self.shutdown_flag:
                logger.info("🏁 Producer finished, waiting for queue to drain...")
                await queue.join()
        
        finally:
            # Cancel workers
            for w in workers:
                w.cancel()
            await asyncio.gather(*workers, return_exceptions=True)
            
            # Final checkpoint
            final_id = current_id if current_id <= end_id else end_id
            await self.save_checkpoint(prefix, final_id)
        
        logger.info("")
        logger.info("=" * 80)
        logger.info(f"✅ {auction_name} SCRAPING COMPLETE!")
        logger.info("=" * 80)
        logger.info("")
    
    async def run(self):
        """Main execution"""
        try:
            # Initialize
            await self.init_db()
            
            # Start DB writers
            self.db_writer_tasks = [
                asyncio.create_task(self.db_writer(i + 1))
                for i in range(self.config.DB_WRITE_WORKERS)
            ]
            logger.info(f"🧵 DB writer workers started: {self.config.DB_WRITE_WORKERS}")
            
            logger.info("")
            logger.info("=" * 80)
            logger.info("🔥 BRUTE FORCE SCRAPER STARTING")
            logger.info("=" * 80)
            logger.info(f"   Range: {self.config.START_ID:,} → {self.config.END_ID:,}")
            logger.info(f"   Concurrency: {self.config.CONCURRENCY} workers")
            logger.info(f"   Proxy: {'✓ Enabled (Session-Per-Request)' if self.config.USE_PROXY else '✗ Disabled'}")
            logger.info(f"   Resume: {'✓ Enabled' if self.config.ENABLE_RESUME else '✗ Disabled'}")
            logger.info(f"   Smart Skip: {'✓ Enabled' if self.config.ENABLE_SMART_SKIP else '✗ Disabled'}")
            logger.info("=" * 80)
            logger.info("")
            
            # Scrape IAAI (prefix 0)
            await self.scrape_range('0')
            
            # Scrape CoPart (prefix 1)
            if not self.shutdown_flag:
                await self.scrape_range('1')
            
            # Final stats
            stats = self.monitor.get_stats()
            
            logger.info("")
            logger.info("=" * 80)
            logger.info("🎉 SCRAPING COMPLETE!")
            logger.info("=" * 80)
            logger.info(f"   Total Success: {stats['successful']:,}")
            logger.info(f"   Total Failed: {stats['failed']:,}")
            logger.info(f"   Success Rate: {stats['success_rate']:.1f}%")
            logger.info(f"   Avg Speed: {stats['requests_per_second']:.1f} req/s")
            logger.info(f"   Duration: {stats['elapsed_seconds']}s ({stats['elapsed_seconds']/3600:.1f}h)")
            logger.info("=" * 80)
            logger.info("")
            
        except KeyboardInterrupt:
            logger.info("\n⚠️  Interrupted by user")
            self.shutdown_flag = True
        except Exception as e:
            logger.error(f"\n❌ Fatal error: {e}")
            import traceback
            logger.error(traceback.format_exc())
        finally:
            # Drain DB queue and stop DB writers
            if self.db_queue:
                await self.db_queue.join()
                for _ in range(self.config.DB_WRITE_WORKERS):
                    await self.db_queue.put(None)
                await asyncio.gather(*self.db_writer_tasks, return_exceptions=True)
            
            # Close database pool
            if self.db_pool:
                await self.db_pool.close()
                logger.info("Database connection pool closed")


# Example usage (you'll need to import your Config, Parser, and Monitor classes)
if __name__ == "__main__":
    from config import Config
    from parser import BidCarsParser
    from monitor import Monitor
    
    config = Config()
    parser = BidCarsParser()
    monitor = Monitor()
    
    scraper = BruteForceScraper(config, parser, monitor)
    asyncio.run(scraper.run())
