#!/usr/bin/env python3
"""
Monitoring and Statistics
"""
import time
from typing import Dict
from datetime import datetime
import logging

logger = logging.getLogger(__name__)


class Monitor:
    """Real-time monitoring and statistics"""
    
    def __init__(self):
        self.start_time = time.time()
        self.stats = {
            'total_processed': 0,
            'successful': 0,
            'failed': 0,
            'not_found_404': 0,
            'rate_limited_429': 0,
            'proxy_errors': 0,
            'parse_errors': 0,
            'db_errors': 0,
            'current_lot': None,
            'last_success_time': None,
            'requests_made': 0,
        }
        self.response_times = []
        self.last_log_time = time.time()
        self.log_interval = 10  # Log stats every 10 seconds
        
    def record_request(self, response_time: float):
        """Record a request"""
        self.stats['requests_made'] += 1
        self.response_times.append(response_time)
        # Keep only last 100 response times
        if len(self.response_times) > 100:
            self.response_times = self.response_times[-100:]
    
    def record_success(self, lot_id: str):
        """Record successful scrape"""
        self.stats['total_processed'] += 1
        self.stats['successful'] += 1
        self.stats['current_lot'] = lot_id
        self.stats['last_success_time'] = time.time()
    
    def record_failure(self, lot_id: str, error_type: str = 'failed'):
        """Record failed scrape"""
        self.stats['total_processed'] += 1
        self.stats['failed'] += 1
        
        if error_type == '404':
            self.stats['not_found_404'] += 1
        elif error_type == '429':
            self.stats['rate_limited_429'] += 1
        elif error_type == 'proxy':
            self.stats['proxy_errors'] += 1
        elif error_type == 'parse':
            self.stats['parse_errors'] += 1
        elif error_type == 'db':
            self.stats['db_errors'] += 1
        
        self.stats['current_lot'] = lot_id
    
    def get_stats(self) -> Dict:
        """Get current statistics"""
        elapsed = time.time() - self.start_time
        
        stats = self.stats.copy()
        stats['elapsed_seconds'] = int(elapsed)
        stats['elapsed_formatted'] = self._format_duration(elapsed)
        
        if self.stats['total_processed'] > 0:
            stats['success_rate'] = (
                self.stats['successful'] / self.stats['total_processed'] * 100
            )
            stats['requests_per_second'] = self.stats['requests_made'] / elapsed
            stats['lots_per_second'] = self.stats['total_processed'] / elapsed
            stats['eta_seconds'] = None  # Can calculate based on remaining
        else:
            stats['success_rate'] = 0
            stats['requests_per_second'] = 0
            stats['lots_per_second'] = 0
        
        if self.response_times:
            stats['avg_response_time'] = sum(self.response_times) / len(self.response_times)
        else:
            stats['avg_response_time'] = 0
        
        return stats
    
    def should_log(self) -> bool:
        """Check if it's time to log stats"""
        if time.time() - self.last_log_time >= self.log_interval:
            self.last_log_time = time.time()
            return True
        return False
    
    def log_stats(self):
        """Log current statistics"""
        stats = self.get_stats()
        
        logger.info("=" * 70)
        logger.info(f"📊 SCRAPER STATISTICS")
        logger.info("-" * 70)
        logger.info(f"Elapsed:     {stats['elapsed_formatted']}")
        logger.info(f"Processed:   {stats['total_processed']:,}")
        logger.info(f"  ✓ Success: {stats['successful']:,} ({stats['success_rate']:.1f}%)")
        logger.info(f"  ✗ Failed:  {stats['failed']:,}")
        logger.info(f"    - 404s:  {stats['not_found_404']:,}")
        logger.info(f"    - 429s:  {stats['rate_limited_429']:,}")
        logger.info(f"    - Proxy: {stats['proxy_errors']:,}")
        logger.info(f"Performance:")
        logger.info(f"  Speed:     {stats['lots_per_second']:.2f} lots/sec")
        logger.info(f"  Requests:  {stats['requests_per_second']:.2f} req/sec")
        logger.info(f"  Avg Time:  {stats['avg_response_time']:.2f}s")
        logger.info(f"Current:     {stats['current_lot']}")
        logger.info("=" * 70)
    
    def _format_duration(self, seconds: float) -> str:
        """Format duration in human-readable format"""
        if seconds < 60:
            return f"{int(seconds)}s"
        elif seconds < 3600:
            mins = int(seconds / 60)
            secs = int(seconds % 60)
            return f"{mins}m {secs}s"
        elif seconds < 86400:
            hours = int(seconds / 3600)
            mins = int((seconds % 3600) / 60)
            return f"{hours}h {mins}m"
        else:
            days = int(seconds / 86400)
            hours = int((seconds % 86400) / 3600)
            return f"{days}d {hours}h"
    
    def get_summary(self) -> str:
        """Get summary string for final report"""
        stats = self.get_stats()
        
        summary = f"""
╔════════════════════════════════════════════════════════════════════╗
║                    SCRAPER RUN SUMMARY                             ║
╠════════════════════════════════════════════════════════════════════╣
║ Total Runtime:      {stats['elapsed_formatted']:<46}║
║ Lots Processed:     {stats['total_processed']:<46,}║
║ Successful:         {stats['successful']:<46,}║
║ Failed:             {stats['failed']:<46,}║
║ Success Rate:       {stats['success_rate']:<45.1f}%║
║ Average Speed:      {stats['lots_per_second']:<45.2f} lots/sec║
╚════════════════════════════════════════════════════════════════════╝
        """
        return summary
