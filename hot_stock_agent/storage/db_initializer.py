import os
import sqlite3
import threading
import duckdb
import shutil
import logging
from datetime import datetime, timedelta

logger = logging.getLogger(__name__)

class DBInitializer:
    _init_lock = threading.Lock()

    def __init__(self, sqlite_path: str = None, duckdb_path: str = None):
        base_dir = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        self.data_dir = os.path.join(base_dir, "data")
        os.makedirs(self.data_dir, exist_ok=True)

        self.sqlite_path = sqlite_path or os.path.join(self.data_dir, "web_system.db")
        self.duckdb_path = duckdb_path or os.path.join(self.data_dir, "quotes.duckdb")
        
    def initialize(self):
        """主入口：执行两库初始化及安全迁移防线"""
        logger.info("Starting DB initialization...")
        self._init_sqlite()
        self._init_duckdb()
        logger.info("DB initialization completed.")

    def _init_sqlite(self):
        has_business_data = self._check_sqlite_business_data()
        
        with sqlite3.connect(self.sqlite_path) as conn:
            conn.row_factory = sqlite3.Row
            cursor = conn.cursor()
            
            # WAL mode
            cursor.execute("PRAGMA journal_mode=WAL;")
            
            # 1. app_settings
            cursor.execute("""
            CREATE TABLE IF NOT EXISTS app_settings (
                key TEXT PRIMARY KEY,
                value TEXT NOT NULL,
                value_type TEXT NOT NULL DEFAULT 'str',
                is_secret INTEGER NOT NULL DEFAULT 0,
                updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
            """)
            cursor.execute("CREATE INDEX IF NOT EXISTS idx_settings_key ON app_settings(key)")
            
            # 2. workflow_runs
            cursor.execute("""
            CREATE TABLE IF NOT EXISTS workflow_runs (
                run_id TEXT PRIMARY KEY,
                workflow_type TEXT NOT NULL,
                trade_date TEXT NOT NULL,
                session_time TEXT,
                task_id TEXT,
                status TEXT NOT NULL,
                data_quality TEXT,
                started_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                finished_at TIMESTAMP,
                source_version TEXT,
                summary TEXT
            )
            """)
            cursor.execute("CREATE INDEX IF NOT EXISTS idx_workflow_date_type ON workflow_runs(trade_date, workflow_type)")
            
            # 3. reports
            cursor.execute("""
            CREATE TABLE IF NOT EXISTS reports (
                report_id TEXT PRIMARY KEY,
                run_id TEXT,
                trade_date TEXT NOT NULL,
                report_type TEXT NOT NULL,
                content_markdown TEXT NOT NULL,
                structured_data_json TEXT,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY(run_id) REFERENCES workflow_runs(run_id)
            )
            """)
            cursor.execute("CREATE INDEX IF NOT EXISTS idx_reports_date_type ON reports(trade_date, report_type)")
            
            # 4. buy_plans
            cursor.execute("""
            CREATE TABLE IF NOT EXISTS buy_plans (
                plan_id TEXT PRIMARY KEY,
                run_id TEXT,
                code TEXT NOT NULL,
                name TEXT NOT NULL,
                price REAL NOT NULL,
                reference_price REAL,
                reference_price_source TEXT,
                reference_price_time TEXT,
                planned_price REAL,
                quantity INTEGER NOT NULL,
                status TEXT NOT NULL,
                source TEXT NOT NULL,
                source_snapshot_id TEXT,
                planned_at TIMESTAMP NOT NULL,
                notes TEXT,
                upgrade_reason TEXT,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY(run_id) REFERENCES workflow_runs(run_id),
                CHECK (source != 'upgrade_backup' OR length(upgrade_reason) >= 10)
            )
            """)
            cursor.execute("CREATE INDEX IF NOT EXISTS idx_buy_plans_status ON buy_plans(status)")
            
            # 5. trades
            cursor.execute("""
            CREATE TABLE IF NOT EXISTS trades (
                trade_id TEXT PRIMARY KEY,
                position_id TEXT NOT NULL,
                plan_id TEXT,
                code TEXT NOT NULL,
                name TEXT NOT NULL,
                side TEXT NOT NULL,
                price REAL NOT NULL,
                quantity INTEGER NOT NULL,
                trade_time TIMESTAMP NOT NULL,
                amount REAL NOT NULL,
                fee REAL DEFAULT 0.0,
                tax REAL DEFAULT 0.0,
                realized_pnl REAL,
                return_pct REAL,
                reason TEXT,
                discipline_tag TEXT,
                source_alert_id TEXT,
                is_t1_compliant INTEGER,
                holding_days INTEGER,
                notes TEXT,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                updated_at TIMESTAMP,
                FOREIGN KEY(plan_id) REFERENCES buy_plans(plan_id),
                FOREIGN KEY(position_id) REFERENCES positions(position_id)
            )
            """)
            cursor.execute("CREATE INDEX IF NOT EXISTS idx_trades_position ON trades(position_id)")
            
            # 6. positions
            cursor.execute("""
            CREATE TABLE IF NOT EXISTS positions (
                position_id TEXT PRIMARY KEY,
                code TEXT NOT NULL,
                name TEXT NOT NULL,
                quantity INTEGER NOT NULL,
                available_quantity INTEGER NOT NULL,
                cost_price REAL NOT NULL,
                current_price REAL NOT NULL,
                status TEXT NOT NULL,
                adj_factor_at_open REAL,
                adj_factor_basis_date TEXT,
                opened_at TIMESTAMP NOT NULL,
                closed_at TIMESTAMP,
                realized_pnl REAL DEFAULT 0.0,
                closed_reason TEXT,
                closed_trade_id TEXT,
                realized_return_pct REAL,
                holding_days INTEGER,
                discipline_summary TEXT,
                last_sell_price REAL,
                source_snapshot_id TEXT,
                candidate_bucket TEXT,
                upgrade_reason TEXT,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
            """)
            cursor.execute("CREATE INDEX IF NOT EXISTS idx_positions_status ON positions(status)")
            
            # 7. exit_strategies
            cursor.execute("""
            CREATE TABLE IF NOT EXISTS exit_strategies (
                strategy_id TEXT PRIMARY KEY,
                position_id TEXT UNIQUE NOT NULL,
                stop_loss_pct REAL NOT NULL DEFAULT -5.0,
                target_profit_pct REAL NOT NULL DEFAULT 10.0,
                trailing_trigger_pct REAL NOT NULL DEFAULT 5.0,
                trailing_drawdown_pct REAL NOT NULL DEFAULT 1.5,
                is_trailing_active INTEGER NOT NULL DEFAULT 0,
                highest_price_since_open REAL,
                highest_profit_pct REAL DEFAULT 0.0,
                trigger_status TEXT NOT NULL DEFAULT 'none',
                triggered_at TIMESTAMP,
                hard_exit_conditions TEXT,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY(position_id) REFERENCES positions(position_id)
            )
            """)
            
            # 8. alerts
            cursor.execute("""
            CREATE TABLE IF NOT EXISTS alerts (
                alert_id TEXT PRIMARY KEY,
                position_id TEXT,
                code TEXT NOT NULL,
                name TEXT NOT NULL,
                alert_type TEXT NOT NULL,
                severity TEXT NOT NULL,
                trigger_price REAL,
                trigger_time TIMESTAMP NOT NULL,
                message TEXT NOT NULL,
                is_read INTEGER NOT NULL DEFAULT 0,
                data_status TEXT NOT NULL DEFAULT 'normal',
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY(position_id) REFERENCES positions(position_id)
            )
            """)
            cursor.execute("CREATE INDEX IF NOT EXISTS idx_alerts_unread ON alerts(is_read)")
            
            # 9. ai_reviews
            cursor.execute("""
            CREATE TABLE IF NOT EXISTS ai_reviews (
                review_id TEXT PRIMARY KEY,
                run_id TEXT,
                trade_date TEXT NOT NULL,
                scope TEXT NOT NULL,
                model_provider TEXT NOT NULL,
                model_name TEXT NOT NULL,
                status TEXT NOT NULL,
                input_snapshot_id TEXT,
                content_markdown TEXT NOT NULL,
                risk_summary TEXT,
                prompt_version TEXT,
                input_hash TEXT,
                error_message TEXT,
                usage_json TEXT,
                is_degraded INTEGER NOT NULL DEFAULT 0,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY(run_id) REFERENCES workflow_runs(run_id)
            )
            """)
            cursor.execute("CREATE INDEX IF NOT EXISTS idx_ai_reviews_date ON ai_reviews(trade_date)")
            
            # 10. trade_calendar
            cursor.execute("""
            CREATE TABLE IF NOT EXISTS trade_calendar (
                exchange TEXT NOT NULL,
                cal_date TEXT NOT NULL,
                is_open INTEGER NOT NULL,
                PRIMARY KEY (exchange, cal_date)
            )
            """)
            cursor.execute("CREATE INDEX IF NOT EXISTS idx_calendar_lookup ON trade_calendar(cal_date, is_open)")
            
            # 11. sync_progress
            cursor.execute("""
            CREATE TABLE IF NOT EXISTS sync_progress (
                sync_key TEXT PRIMARY KEY,
                start_date TEXT NOT NULL,
                end_date TEXT NOT NULL,
                last_sync_date TEXT,
                status TEXT NOT NULL,
                retry_after TIMESTAMP,
                updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
            """)
            
            # 12. scheduler_jobs
            cursor.execute("""
            CREATE TABLE IF NOT EXISTS scheduler_jobs (
                job_id TEXT PRIMARY KEY,
                job_type TEXT NOT NULL,
                job_name TEXT,
                enabled INTEGER NOT NULL DEFAULT 0,
                status TEXT NOT NULL,
                schedule_type TEXT,
                schedule_value TEXT,
                last_run_at TIMESTAMP,
                next_run TEXT,
                last_task_id TEXT,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
            """)

            # 13. data_gap_summaries
            cursor.execute("""
            CREATE TABLE IF NOT EXISTS data_gap_summaries (
                gap_id TEXT PRIMARY KEY,
                dataset TEXT NOT NULL,
                start_date TEXT NOT NULL,
                end_date TEXT NOT NULL,
                expected_days INTEGER NOT NULL,
                synced_days INTEGER NOT NULL,
                missing_days INTEGER NOT NULL,
                coverage_pct REAL NOT NULL,
                sample_missing_dates TEXT,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
            """)
            
            # 13. schema_migrations
            cursor.execute("""
            CREATE TABLE IF NOT EXISTS schema_migrations (
                version INTEGER PRIMARY KEY,
                applied_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                description TEXT
            )
            """)
            
            # 14. task_runs (保留)
            cursor.execute("""
            CREATE TABLE IF NOT EXISTS task_runs (
                task_id TEXT PRIMARY KEY,
                task_type TEXT NOT NULL DEFAULT 'unknown',
                task_name TEXT NOT NULL,
                status TEXT NOT NULL,
                progress INTEGER DEFAULT 0,
                started_at TIMESTAMP,
                finished_at TIMESTAMP,
                error_message TEXT,
                logs TEXT,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
            """)
            
            # 15. task_locks (保留)
            cursor.execute("""
            CREATE TABLE IF NOT EXISTS task_locks (
                lock_name TEXT PRIMARY KEY,
                task_id TEXT,
                acquired_at TIMESTAMP,
                expires_at TIMESTAMP,
                last_heartbeat_at TIMESTAMP
            )
            """)
            
            # 16. P4: strategy_memory_items
            cursor.execute("""
            CREATE TABLE IF NOT EXISTS strategy_memory_items (
                memory_id TEXT PRIMARY KEY,
                snapshot_id TEXT UNIQUE NOT NULL,
                run_id TEXT,
                trade_date TEXT NOT NULL,
                workflow_type TEXT NOT NULL,
                code TEXT NOT NULL,
                name TEXT NOT NULL,
                rank INTEGER,
                candidate_bucket TEXT,
                layer TEXT,
                total_score REAL,
                first_score REAL,
                theme TEXT,
                buy_trigger_condition TEXT,
                trading_strategy_json TEXT,
                reference_price REAL,
                reference_price_source TEXT,
                reference_price_time TEXT,
                has_buy_plan INTEGER NOT NULL DEFAULT 0,
                has_confirmed_buy INTEGER NOT NULL DEFAULT 0,
                has_closed_trade INTEGER NOT NULL DEFAULT 0,
                source_plan_id TEXT,
                source_position_id TEXT,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
            """)
            cursor.execute(
                "CREATE INDEX IF NOT EXISTS idx_strategy_memory_items_date "
                "ON strategy_memory_items(trade_date)"
            )
            cursor.execute(
                "CREATE INDEX IF NOT EXISTS idx_strategy_memory_items_code "
                "ON strategy_memory_items(code)"
            )
            cursor.execute(
                "CREATE INDEX IF NOT EXISTS idx_strategy_memory_items_bucket "
                "ON strategy_memory_items(candidate_bucket)"
            )

            # 17. P4: strategy_memory_outcomes
            cursor.execute("""
            CREATE TABLE IF NOT EXISTS strategy_memory_outcomes (
                outcome_id TEXT PRIMARY KEY,
                memory_id TEXT NOT NULL,
                horizon_days INTEGER NOT NULL,
                start_date TEXT NOT NULL,
                end_date TEXT,
                reference_price REAL,
                end_close_price REAL,
                max_high_price REAL,
                min_low_price REAL,
                close_return_pct REAL,
                max_return_pct REAL,
                max_drawdown_pct REAL,
                hit_profit_3 INTEGER NOT NULL DEFAULT 0,
                hit_profit_5 INTEGER NOT NULL DEFAULT 0,
                hit_stop_3 INTEGER NOT NULL DEFAULT 0,
                hit_stop_5 INTEGER NOT NULL DEFAULT 0,
                data_status TEXT NOT NULL DEFAULT 'pending',
                error_message TEXT,
                computed_at TIMESTAMP,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                UNIQUE(memory_id, horizon_days),
                FOREIGN KEY(memory_id) REFERENCES strategy_memory_items(memory_id)
            )
            """)
            cursor.execute(
                "CREATE INDEX IF NOT EXISTS idx_strategy_memory_outcomes_memory "
                "ON strategy_memory_outcomes(memory_id)"
            )
            cursor.execute(
                "CREATE INDEX IF NOT EXISTS idx_strategy_memory_outcomes_status "
                "ON strategy_memory_outcomes(data_status)"
            )

            # 18. P4: strategy_memory_metrics
            cursor.execute("""
            CREATE TABLE IF NOT EXISTS strategy_memory_metrics (
                metric_id TEXT PRIMARY KEY,
                metric_date TEXT NOT NULL,
                window_name TEXT NOT NULL,
                window_start TEXT NOT NULL,
                window_end TEXT NOT NULL,
                group_type TEXT NOT NULL,
                group_value TEXT NOT NULL,
                horizon_days INTEGER NOT NULL,
                sample_count INTEGER NOT NULL,
                success_count INTEGER NOT NULL,
                avg_close_return_pct REAL,
                avg_max_return_pct REAL,
                avg_max_drawdown_pct REAL,
                win_rate_profit_3 REAL,
                win_rate_profit_5 REAL,
                stop_rate_3 REAL,
                stop_rate_5 REAL,
                computed_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                UNIQUE(metric_date, window_name, group_type, group_value, horizon_days)
            )
            """)
            cursor.execute(
                "CREATE INDEX IF NOT EXISTS idx_strategy_memory_metrics_lookup "
                "ON strategy_memory_metrics(window_name, horizon_days, group_type)"
            )

            # 19. P7: postmarket_reviews
            cursor.execute("""
            CREATE TABLE IF NOT EXISTS postmarket_reviews (
                review_id TEXT PRIMARY KEY,
                trade_date TEXT NOT NULL UNIQUE,
                status TEXT NOT NULL,
                data_status TEXT NOT NULL,
                source_dashboard_json TEXT NOT NULL,
                summary_json TEXT NOT NULL,
                discipline_json TEXT NOT NULL,
                next_day_focus_json TEXT NOT NULL,
                review_markdown TEXT NOT NULL,
                generated_at TIMESTAMP NOT NULL,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
            """)
            cursor.execute(
                "CREATE INDEX IF NOT EXISTS idx_postmarket_reviews_date "
                "ON postmarket_reviews(trade_date)"
            )

            # 20. P7.5: task_events (结构化任务日志)
            cursor.execute("""
            CREATE TABLE IF NOT EXISTS task_events (
                event_id TEXT PRIMARY KEY,
                task_id TEXT NOT NULL,
                event_time TIMESTAMP NOT NULL,
                stage TEXT NOT NULL,
                level TEXT NOT NULL,
                title TEXT NOT NULL,
                summary TEXT NOT NULL,
                metrics_json TEXT,
                raw_ref TEXT,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
            """)
            cursor.execute(
                "CREATE INDEX IF NOT EXISTS idx_task_events_task "
                "ON task_events(task_id, event_time)"
            )

            # 21. P7.5: maintenance_backups
            cursor.execute("""
            CREATE TABLE IF NOT EXISTS maintenance_backups (
                backup_id TEXT PRIMARY KEY,
                trade_date TEXT NOT NULL,
                backup_path TEXT NOT NULL,
                file_size INTEGER DEFAULT 0,
                tables_cleared TEXT,
                rows_deleted INTEGER DEFAULT 0,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
            """)

            # 22. P7.5: intraday_checkpoints
            cursor.execute("""
            CREATE TABLE IF NOT EXISTS intraday_checkpoints (
                checkpoint_id TEXT PRIMARY KEY,
                trade_date TEXT NOT NULL,
                time_label TEXT NOT NULL,
                data_status TEXT NOT NULL,
                top20_summary_json TEXT,
                position_summary_json TEXT,
                sector_summary_json TEXT,
                generated_at TIMESTAMP NOT NULL,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
            """)
            cursor.execute(
                "CREATE INDEX IF NOT EXISTS idx_intraday_checkpoints_date "
                "ON intraday_checkpoints(trade_date, time_label)"
            )

            # 23. P7.5: intraday_sector_flows
            cursor.execute("""
            CREATE TABLE IF NOT EXISTS intraday_sector_flows (
                flow_id TEXT PRIMARY KEY,
                trade_date TEXT NOT NULL,
                time_label TEXT NOT NULL,
                sector_name TEXT NOT NULL,
                sector_code TEXT,
                direction TEXT NOT NULL,
                net_amount REAL DEFAULT 0.0,
                pct_change REAL DEFAULT 0.0,
                rank INTEGER DEFAULT 0,
                data_status TEXT NOT NULL,
                generated_at TIMESTAMP NOT NULL,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
            """)
            cursor.execute(
                "CREATE INDEX IF NOT EXISTS idx_intraday_sector_flows_lookup "
                "ON intraday_sector_flows(trade_date, time_label, direction)"
            )

            # 24. P7.5: intraday_sector_leaders
            cursor.execute("""
            CREATE TABLE IF NOT EXISTS intraday_sector_leaders (
                leader_id TEXT PRIMARY KEY,
                trade_date TEXT NOT NULL,
                time_label TEXT NOT NULL,
                sector_name TEXT NOT NULL,
                sector_status TEXT,
                leader_type TEXT NOT NULL,
                code TEXT NOT NULL,
                name TEXT NOT NULL,
                reason TEXT,
                data_status TEXT NOT NULL,
                generated_at TIMESTAMP NOT NULL,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
            """)
            cursor.execute(
                "CREATE INDEX IF NOT EXISTS idx_intraday_sector_leaders_lookup "
                "ON intraday_sector_leaders(trade_date, time_label, sector_name)"
            )

            # 25. P7.5: intraday_news_events
            cursor.execute("""
            CREATE TABLE IF NOT EXISTS intraday_news_events (
                event_id TEXT PRIMARY KEY,
                trade_date TEXT NOT NULL,
                time_label TEXT NOT NULL,
                news_hash TEXT NOT NULL UNIQUE,
                title TEXT NOT NULL,
                content TEXT,
                pub_time TEXT,
                source TEXT,
                data_status TEXT NOT NULL,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
            """)
            cursor.execute(
                "CREATE INDEX IF NOT EXISTS idx_intraday_news_events_date "
                "ON intraday_news_events(trade_date, time_label)"
            )

            # 26. P7.5: intraday_news_analysis
            cursor.execute("""
            CREATE TABLE IF NOT EXISTS intraday_news_analysis (
                analysis_id TEXT PRIMARY KEY,
                trade_date TEXT NOT NULL,
                time_label TEXT NOT NULL,
                window_start TEXT NOT NULL,
                window_end TEXT NOT NULL,
                total_news INTEGER DEFAULT 0,
                valid_news INTEGER DEFAULT 0,
                related_sectors_json TEXT,
                related_stocks_json TEXT,
                sentiment_summary_json TEXT,
                impact_notes TEXT,
                data_status TEXT NOT NULL,
                generated_at TIMESTAMP NOT NULL,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
            """)
            cursor.execute(
                "CREATE INDEX IF NOT EXISTS idx_intraday_news_analysis_date "
                "ON intraday_news_analysis(trade_date, time_label)"
            )

            # 插入默认配置
            cursor.execute("INSERT OR IGNORE INTO app_settings (key, value) VALUES ('tushare_token', '')")
            cursor.execute("INSERT OR IGNORE INTO app_settings (key, value) VALUES ('qpm_limit', '60')")
            cursor.execute("INSERT OR IGNORE INTO app_settings (key, value) VALUES ('windows_notification_enabled', '0')")
            
            # 执行列检测与安全增量迁移
            self._migrate_sqlite_columns(cursor, has_business_data)
            conn.commit()

    def _init_duckdb(self):
        has_business_data = self._check_duckdb_business_data()

        with self._init_lock:
            conn = duckdb.connect(self.duckdb_path)
            
            # 1. strategy_snapshots
            conn.execute("""
            CREATE TABLE IF NOT EXISTS strategy_snapshots (
                snapshot_id VARCHAR PRIMARY KEY,
                run_id VARCHAR,
                trade_date VARCHAR,
                rank INTEGER,
                candidate_bucket VARCHAR,
                code VARCHAR,
                name VARCHAR,
                layer VARCHAR,
                total_score DOUBLE,
                first_score DOUBLE,
                score_details_json VARCHAR,
                theme VARCHAR,
                sector VARCHAR,
                buy_trigger_condition VARCHAR,
                trading_strategy_json VARCHAR,
                reference_price DOUBLE,
                reference_price_source VARCHAR,
                reference_price_time VARCHAR,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
            """)
            
            # 2. stock_basic
            conn.execute("""
            CREATE TABLE IF NOT EXISTS stock_basic (
                code VARCHAR PRIMARY KEY,
                name VARCHAR,
                area VARCHAR,
                industry VARCHAR,
                list_date VARCHAR,
                market VARCHAR,
                is_hs VARCHAR
            )
            """)
            
            # 3. daily_quotes
            conn.execute("""
            CREATE TABLE IF NOT EXISTS daily_quotes (
                code VARCHAR,
                trade_date VARCHAR,
                open DOUBLE,
                high DOUBLE,
                low DOUBLE,
                close DOUBLE,
                pre_close DOUBLE,
                change DOUBLE,
                pct_chg DOUBLE,
                vol DOUBLE,
                amount DOUBLE,
                open_qfq DOUBLE,
                high_qfq DOUBLE,
                low_qfq DOUBLE,
                close_qfq DOUBLE,
                PRIMARY KEY (code, trade_date)
            )
            """)
            
            # 4. adj_factors
            conn.execute("""
            CREATE TABLE IF NOT EXISTS adj_factors (
                code VARCHAR,
                trade_date VARCHAR,
                adj_factor DOUBLE,
                PRIMARY KEY (code, trade_date)
            )
            """)
            
            # 5. daily_basic
            conn.execute("""
            CREATE TABLE IF NOT EXISTS daily_basic (
                code VARCHAR,
                trade_date VARCHAR,
                turnover_rate DOUBLE,
                pe DOUBLE,
                pb DOUBLE,
                total_share DOUBLE,
                float_share DOUBLE,
                total_mv DOUBLE,
                circ_mv DOUBLE,
                PRIMARY KEY (code, trade_date)
            )
            """)
            
            # 6. concept_basic
            conn.execute("""
            CREATE TABLE IF NOT EXISTS concept_basic (
                concept_code VARCHAR PRIMARY KEY,
                concept_name VARCHAR
            )
            """)

            # 7. stock_concept_map
            conn.execute("""
            CREATE TABLE IF NOT EXISTS stock_concept_map (
                code VARCHAR,
                concept_code VARCHAR,
                PRIMARY KEY (code, concept_code)
            )
            """)

            # 8. limit_prices
            conn.execute("""
            CREATE TABLE IF NOT EXISTS limit_prices (
                code VARCHAR,
                trade_date VARCHAR,
                up_limit DOUBLE,
                down_limit DOUBLE,
                PRIMARY KEY (code, trade_date)
            )
            """)

            # 9. strategy_outcomes
            conn.execute("""
            CREATE TABLE IF NOT EXISTS strategy_outcomes (
                snapshot_id VARCHAR PRIMARY KEY,
                code VARCHAR,
                pnl_1d DOUBLE,
                pnl_3d DOUBLE,
                pnl_5d DOUBLE,
                pnl_10d DOUBLE,
                status_1d VARCHAR,
                status_3d VARCHAR,
                status_5d VARCHAR,
                status_10d VARCHAR,
                updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
            """)
            
            # 7. candidate_snapshots
            conn.execute("""
            CREATE TABLE IF NOT EXISTS candidate_snapshots (
                snapshot_id VARCHAR PRIMARY KEY,
                run_id VARCHAR,
                trade_date VARCHAR,
                code VARCHAR,
                name VARCHAR,
                layer VARCHAR,
                source VARCHAR,
                reason VARCHAR,
                raw_json VARCHAR,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
            """)
            
            # 8. intraday_snapshots
            conn.execute("""
            CREATE TABLE IF NOT EXISTS intraday_snapshots (
                snapshot_id VARCHAR PRIMARY KEY,
                run_id VARCHAR,
                trade_date VARCHAR,
                session_time VARCHAR,
                market_status_json VARCHAR,
                theme_rotation_json VARCHAR,
                turnover_leaders_json VARCHAR,
                alerts_json VARCHAR,
                stock_list_json VARCHAR,
                raw_json VARCHAR,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
            """)
            
            self._migrate_duckdb_columns(conn, has_business_data)
            conn.close()

    def _check_sqlite_business_data(self) -> bool:
        if not os.path.exists(self.sqlite_path):
            return False
        try:
            with sqlite3.connect(self.sqlite_path) as conn:
                cursor = conn.cursor()
                for table in ['buy_plans', 'positions', 'ai_reviews']:
                    cursor.execute(f"SELECT name FROM sqlite_master WHERE type='table' AND name='{table}'")
                    if cursor.fetchone():
                        cursor.execute(f"SELECT COUNT(*) FROM {table}")
                        if cursor.fetchone()[0] > 0:
                            return True
            return False
        except Exception:
            return False

    def _check_duckdb_business_data(self) -> bool:
        if not os.path.exists(self.duckdb_path):
            return False
        try:
            conn = duckdb.connect(self.duckdb_path, read_only=True)
            for table in ['strategy_snapshots']:
                try:
                    res = conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone()
                    if res and res[0] > 0:
                        conn.close()
                        return True
                except duckdb.CatalogException:
                    pass
            conn.close()
            return False
        except Exception:
            return False

    def _migrate_sqlite_columns(self, cursor, has_business_data):
        # P7.5-B: 检测旧 scheduler_jobs 表（含 cron 列）并重建
        try:
            cols = {row[1] for row in cursor.execute("PRAGMA table_info(scheduler_jobs)").fetchall()}
            if "cron" in cols:
                cursor.execute("DROP TABLE scheduler_jobs")
                cursor.execute("""
                CREATE TABLE scheduler_jobs (
                    job_id TEXT PRIMARY KEY,
                    job_type TEXT NOT NULL,
                    job_name TEXT,
                    enabled INTEGER NOT NULL DEFAULT 0,
                    status TEXT NOT NULL,
                    schedule_type TEXT,
                    schedule_value TEXT,
                    last_run_at TIMESTAMP,
                    next_run TEXT,
                    last_task_id TEXT,
                    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                )
                """)
        except Exception:
            pass

        expected_columns = {
            'positions': {'source_snapshot_id': 'TEXT', 'candidate_bucket': 'TEXT', 'upgrade_reason': 'TEXT',
                          'closed_reason': 'TEXT', 'closed_trade_id': 'TEXT', 'realized_return_pct': 'REAL',
                          'holding_days': 'INTEGER', 'discipline_summary': 'TEXT', 'last_sell_price': 'REAL'},
            'trades': {'plan_id': 'TEXT', 'position_id': 'TEXT',
                       'realized_pnl': 'REAL', 'return_pct': 'REAL', 'reason': 'TEXT',
                       'discipline_tag': 'TEXT', 'source_alert_id': 'TEXT', 'is_t1_compliant': 'INTEGER',
                       'holding_days': 'INTEGER', 'updated_at': 'TIMESTAMP'},
            'ai_reviews': {'input_hash': 'TEXT'},
            'task_runs': {
                'task_type': 'TEXT DEFAULT ''unknown''',
                'started_at': 'TIMESTAMP',
                'finished_at': 'TIMESTAMP',
                'created_at': 'TIMESTAMP DEFAULT CURRENT_TIMESTAMP',
                'updated_at': 'TIMESTAMP DEFAULT CURRENT_TIMESTAMP',
            },
            'buy_plans': {
                'reference_price': 'REAL', 'reference_price_source': 'TEXT', 'reference_price_time': 'TEXT',
                'planned_price': 'REAL', 'run_id': 'TEXT', 'source_snapshot_id': 'TEXT',
                'upgrade_reason': 'TEXT', 'created_at': 'TEXT', 'planned_at': 'TIMESTAMP',
            },
            'sync_progress': {'start_date': 'TEXT', 'end_date': 'TEXT', 'retry_after': 'TIMESTAMP'},
            'strategy_memory_items': {
                'has_buy_plan': 'INTEGER NOT NULL DEFAULT 0',
                'has_confirmed_buy': 'INTEGER NOT NULL DEFAULT 0',
                'has_closed_trade': 'INTEGER NOT NULL DEFAULT 0',
                'source_plan_id': 'TEXT',
                'source_position_id': 'TEXT',
                'created_at': 'TIMESTAMP DEFAULT CURRENT_TIMESTAMP',
                'updated_at': 'TIMESTAMP DEFAULT CURRENT_TIMESTAMP',
            },
            'strategy_memory_outcomes': {
                'data_status': 'TEXT NOT NULL DEFAULT \'pending\'',
                'error_message': 'TEXT',
                'computed_at': 'TIMESTAMP',
                'created_at': 'TIMESTAMP DEFAULT CURRENT_TIMESTAMP',
                'updated_at': 'TIMESTAMP DEFAULT CURRENT_TIMESTAMP',
            },
            'strategy_memory_metrics': {
                'computed_at': 'TIMESTAMP DEFAULT CURRENT_TIMESTAMP',
            },
            'exit_strategies': {
                'is_trailing_active': 'INTEGER NOT NULL DEFAULT 0',
                'highest_price_since_open': 'REAL',
                'highest_profit_pct': 'REAL DEFAULT 0.0',
                'trigger_status': 'TEXT NOT NULL DEFAULT \'none\'',
                'triggered_at': 'TIMESTAMP',
                'hard_exit_conditions': 'TEXT',
                'created_at': 'TIMESTAMP DEFAULT CURRENT_TIMESTAMP',
                'updated_at': 'TIMESTAMP DEFAULT CURRENT_TIMESTAMP',
            },
        }

        for table, cols in expected_columns.items():
            cursor.execute(f"SELECT name FROM sqlite_master WHERE type='table' AND name='{table}'")
            if not cursor.fetchone():
                continue

            cursor.execute(f"PRAGMA table_info({table})")
            existing_cols = [row[1] for row in cursor.fetchall()]

            for col_name, col_type in cols.items():
                if col_name not in existing_cols:
                    try:
                        cursor.execute(f"ALTER TABLE {table} ADD COLUMN {col_name} {col_type}")
                        logger.info(f"SQLite migration: Added {col_name} to {table}")
                    except sqlite3.OperationalError as e:
                        self._handle_migration_failure("SQLite", table, col_name, e, has_business_data, self.sqlite_path)

        # Rename legacy exit_strategies columns to match current code convention.
        # Old: trailing_profit_pct → trailing_trigger_pct, max_drawdown_pct → trailing_drawdown_pct
        cursor.execute("SELECT name FROM sqlite_master WHERE type='table' AND name='exit_strategies'")
        if cursor.fetchone():
            cursor.execute("PRAGMA table_info(exit_strategies)")
            existing = {row[1] for row in cursor.fetchall()}
            renames = {"trailing_profit_pct": "trailing_trigger_pct", "max_drawdown_pct": "trailing_drawdown_pct"}
            for old_name, new_name in renames.items():
                if old_name in existing and new_name not in existing:
                    try:
                        cursor.execute(f"ALTER TABLE exit_strategies RENAME COLUMN {old_name} TO {new_name}")
                        logger.info(f"SQLite migration: Renamed exit_strategies.{old_name} → {new_name}")
                    except sqlite3.OperationalError as e:
                        logger.warning(f"SQLite migration: Could not rename {old_name}: {e}")

    def _migrate_duckdb_columns(self, conn, has_business_data):
        # strategy_snapshots has undergone a full schema redesign.
        # If the old schema is detected (missing run_id, or has snapshot_date), rebuild.
        try:
            existing = [r[0] for r in conn.execute("DESCRIBE strategy_snapshots").fetchall()]
        except duckdb.CatalogException:
            existing = []

        if existing and 'run_id' not in existing:
            logger.warning("DuckDB strategy_snapshots has old schema, rebuilding table.")
            conn.execute("DROP TABLE IF EXISTS strategy_snapshots")
            conn.execute("""
                CREATE TABLE strategy_snapshots (
                    snapshot_id VARCHAR PRIMARY KEY,
                    run_id VARCHAR,
                    trade_date VARCHAR,
                    rank INTEGER,
                    candidate_bucket VARCHAR,
                    code VARCHAR,
                    name VARCHAR,
                    layer VARCHAR,
                    total_score DOUBLE,
                    first_score DOUBLE,
                    score_details_json VARCHAR,
                    theme VARCHAR,
                    sector VARCHAR,
                    buy_trigger_condition VARCHAR,
                    trading_strategy_json VARCHAR,
                    reference_price DOUBLE,
                    reference_price_source VARCHAR,
                    reference_price_time VARCHAR,
                    dragon_type VARCHAR,
                    dragon_confidence INTEGER,
                    dragon_reason VARCHAR,
                    dragon_verify VARCHAR,
                    trade_plan_json VARCHAR,
                    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                )
            """)
            logger.info("DuckDB strategy_snapshots rebuilt with current schema.")
            return

        expected_columns = {
            'strategy_snapshots': {
                'trading_strategy_json': 'VARCHAR',
                'dragon_type': 'VARCHAR',
                'dragon_confidence': 'INTEGER',
                'dragon_reason': 'VARCHAR',
                'dragon_verify': 'VARCHAR',
                'trade_plan_json': 'VARCHAR',
            },
        }
        
        for table, cols in expected_columns.items():
            try:
                res = conn.execute(f"DESCRIBE {table}").fetchall()
                existing_cols = [row[0] for row in res]
            except duckdb.CatalogException:
                continue
                
            for col_name, col_type in cols.items():
                if col_name not in existing_cols:
                    try:
                        conn.execute(f"ALTER TABLE {table} ADD COLUMN {col_name} {col_type}")
                        logger.info(f"DuckDB migration: Added {col_name} to {table}")
                    except Exception as e:
                        self._handle_migration_failure("DuckDB", table, col_name, e, has_business_data, self.duckdb_path)

    def _handle_migration_failure(self, db_type, table, col_name, error, has_business_data, db_path):
        if has_business_data:
            msg = f"FATAL: Migration failed for {db_type} table {table} (adding {col_name}). Existing business data found. REBUILD ABORTED to prevent data loss! Error: {error}"
            logger.error(msg)
            self._write_migration_report(msg, db_path, rebuilt=False)
            raise RuntimeError(msg)
        else:
            timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
            backup_path = f"{db_path}.bak_{timestamp}"
            shutil.copy2(db_path, backup_path)
            
            msg = f"WARNING: Migration failed for {db_type} table {table}. No business data found, rebuilding. Backup saved to {backup_path}. Error: {error}"
            logger.warning(msg)
            self._write_migration_report(msg, db_path, rebuilt=True, backup_path=backup_path)
            
            # Simple destructive rebuild for empty DB
            os.remove(db_path)
            if db_type == "SQLite":
                self._init_sqlite()
            else:
                self._init_duckdb()

    def _write_migration_report(self, reason, db_path, rebuilt, backup_path=None):
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        report_path = os.path.join(self.data_dir, f"migration_report_{timestamp}.md")
        with open(report_path, "w", encoding="utf-8") as f:
            f.write(f"# 数据迁移与重建报告\n\n")
            f.write(f"- **时间**: {datetime.now()}\n")
            f.write(f"- **目标数据库**: {db_path}\n")
            f.write(f"- **是否重建**: {'是' if rebuilt else '否 (已拦截)'}\n")
            if backup_path:
                f.write(f"- **备份路径**: {backup_path}\n")
            f.write(f"- **原因/错误信息**: {reason}\n")
            f.write(f"\n*此报告由 db_initializer.py 自动生成以确保数据安全追溯。*\n")

def recover_stale_runs(sqlite_path: str = None):
    """
    陈旧运行自动恢复机制：扫描 status = 'running' 且超时 1 小时的记录，强制设为 failed 并追加 [stale timeout] 标识。
    """
    if sqlite_path is None:
        base_dir = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        sqlite_path = os.path.join(base_dir, "data", "web_system.db")
        
    if not os.path.exists(sqlite_path):
        return
        
    try:
        with sqlite3.connect(sqlite_path) as conn:
            cursor = conn.cursor()
            one_hour_ago = (datetime.now() - timedelta(hours=1)).strftime("%Y-%m-%d %H:%M:%S")
            
            cursor.execute(
                "SELECT run_id, summary FROM workflow_runs WHERE status = 'running' AND started_at < ?",
                (one_hour_ago,)
            )
            stale_runs = cursor.fetchall()
            
            for row in stale_runs:
                run_id = row[0]
                summary = row[1] or ""
                new_summary = summary + "\n[stale timeout] 任务超时强制清理" if summary else "[stale timeout] 任务超时强制清理"
                
                cursor.execute(
                    "UPDATE workflow_runs SET status = 'failed', summary = ? WHERE run_id = ?",
                    (new_summary, run_id)
                )
            conn.commit()
            if stale_runs:
                logger.info(f"Recovered {len(stale_runs)} stale workflow runs.")
    except Exception as e:
        logger.error(f"Failed to recover stale runs: {e}")

if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    init = DBInitializer()
    init.initialize()
