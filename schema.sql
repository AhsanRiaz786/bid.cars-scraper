-- PostgreSQL Database Schema for bid.cars scraper

-- Main auctions table
CREATE TABLE IF NOT EXISTS auctions (
    lot_id BIGINT PRIMARY KEY,
    vin VARCHAR(17),
    url TEXT NOT NULL,
    auction VARCHAR(10) NOT NULL, -- 'iaai' or 'copart'
    title TEXT,
    
    -- Dates
    parsed_date TIMESTAMP DEFAULT NOW(),
    sale_date DATE,
    auction_date DATE,
    
    -- Vehicle Info
    year INT,
    make TEXT,
    model TEXT,
    series TEXT,
    exterior_color TEXT,
    interior_color TEXT,
    transmission TEXT,
    fuel_type TEXT,
    engine TEXT,
    cylinders TEXT,
    drive_line_type TEXT,
    body_style TEXT,
    
    -- Location
    location TEXT,
    shipping_from TEXT,
    
    -- Seller & Document
    seller TEXT,
    sale_document TEXT,
    
    -- Condition & Damage
    status TEXT, -- 'sold', 'not_sold', etc.
    odometer INT,
    loss TEXT,
    primary_damage TEXT,
    secondary_damage TEXT,
    keys_available BOOLEAN,
    condition TEXT, -- 'run_and_drives', etc.
    
    -- Financial
    final_bid NUMERIC(12, 2),
    actual_cash_value NUMERIC(12, 2),
    estimate_repair_cost NUMERIC(12, 2),
    
    -- Other
    restraint_system TEXT,
    
    -- Metadata
    created_at TIMESTAMP DEFAULT NOW(),
    updated_at TIMESTAMP DEFAULT NOW(),
    
    -- Full page HTML (optional, for debugging)
    raw_html TEXT
);

-- Create indexes
CREATE INDEX IF NOT EXISTS idx_auctions_vin ON auctions(vin);
CREATE INDEX IF NOT EXISTS idx_auctions_auction_date ON auctions(auction_date);
CREATE INDEX IF NOT EXISTS idx_auctions_auction ON auctions(auction);
CREATE INDEX IF NOT EXISTS idx_auctions_make_model ON auctions(make, model);
CREATE INDEX IF NOT EXISTS idx_auctions_year ON auctions(year);
CREATE INDEX IF NOT EXISTS idx_auctions_sale_date ON auctions(sale_date);
CREATE INDEX IF NOT EXISTS idx_auctions_status ON auctions(status);

-- Photos table
CREATE TABLE IF NOT EXISTS car_photos (
    id SERIAL PRIMARY KEY,
    lot_id BIGINT NOT NULL,
    url TEXT NOT NULL,
    photo_number INT,
    created_at TIMESTAMP DEFAULT NOW(),
    FOREIGN KEY (lot_id) REFERENCES auctions(lot_id) ON DELETE CASCADE,
    UNIQUE(lot_id, url)
);

CREATE INDEX IF NOT EXISTS idx_car_photos_lot_id ON car_photos(lot_id);

-- Progress tracking table
CREATE TABLE IF NOT EXISTS scrape_progress (
    id SERIAL PRIMARY KEY,
    source VARCHAR(10) NOT NULL, -- 'iaai' or 'copart'
    last_id BIGINT NOT NULL,
    last_processed_id BIGINT,
    total_processed BIGINT DEFAULT 0,
    total_successful BIGINT DEFAULT 0,
    total_failed BIGINT DEFAULT 0,
    total_404 BIGINT DEFAULT 0,
    last_updated TIMESTAMP DEFAULT NOW(),
    UNIQUE(source)
);

-- Discovered lot IDs (from discovery phase)
CREATE TABLE IF NOT EXISTS discovered_lots (
    id SERIAL PRIMARY KEY,
    auction_prefix VARCHAR(1) NOT NULL, -- '0' or '1'
    lot_id BIGINT NOT NULL,
    discovered_at TIMESTAMP DEFAULT NOW(),
    scraped BOOLEAN DEFAULT FALSE,
    scraped_at TIMESTAMP,
    UNIQUE(auction_prefix, lot_id)
);

CREATE INDEX IF NOT EXISTS idx_discovered_lots_scraped ON discovered_lots(scraped);
CREATE INDEX IF NOT EXISTS idx_discovered_lots_auction_prefix ON discovered_lots(auction_prefix);

-- Failed scrapes log
CREATE TABLE IF NOT EXISTS failed_scrapes (
    id SERIAL PRIMARY KEY,
    auction_prefix VARCHAR(1) NOT NULL,
    lot_id BIGINT NOT NULL,
    url TEXT,
    error_message TEXT,
    status_code INT,
    retry_count INT DEFAULT 0,
    last_attempt TIMESTAMP DEFAULT NOW(),
    created_at TIMESTAMP DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_failed_scrapes_retry ON failed_scrapes(retry_count, last_attempt);

-- Statistics table
CREATE TABLE IF NOT EXISTS scrape_stats (
    id SERIAL PRIMARY KEY,
    timestamp TIMESTAMP DEFAULT NOW(),
    source VARCHAR(10),
    requests_made INT DEFAULT 0,
    successful_scrapes INT DEFAULT 0,
    failed_scrapes INT DEFAULT 0,
    rate_limited INT DEFAULT 0,
    proxies_failed INT DEFAULT 0,
    avg_response_time NUMERIC(10, 2)
);

-- Insert initial progress records
INSERT INTO scrape_progress (source, last_id, last_processed_id) 
VALUES ('iaai', 1000000, 0), ('copart', 1000000, 0)
ON CONFLICT (source) DO NOTHING;
