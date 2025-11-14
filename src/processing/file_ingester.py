"""
delPHI Oracle - File Ingester
Ingests and processes local files (PDF, CSV, TXT, MD, JSON) for data fusion
"""

import asyncio
from typing import List, Dict, Optional, Any, Union
from datetime import datetime
from pathlib import Path
from dataclasses import dataclass
import hashlib
import json
import csv
import mimetypes

try:
    import PyPDF2
    PDF_AVAILABLE = True
except ImportError:
    PDF_AVAILABLE = False
    
try:
    import pandas as pd
    PANDAS_AVAILABLE = True
except ImportError:
    PANDAS_AVAILABLE = False

from ..core.config import config
from ..core.logging import logger, monitor_performance, ProcessingError
from ..storage.sqlite_manager import sqlite_manager


@dataclass
class IngestedFile:
    """Represents an ingested file"""
    id: str
    file_path: str
    file_type: str
    file_size: int
    content_preview: str
    full_content: Optional[str]
    metadata: Dict[str, Any]
    ingested_at: datetime
    processed: bool


class FileIngester:
    """Ingests and processes various file types"""
    
    def __init__(self):
        self.db_table = "ingested_files"
        self.supported_types = {
            '.txt': 'text',
            '.md': 'markdown',
            '.json': 'json',
            '.csv': 'csv',
            '.pdf': 'pdf',
            '.log': 'log'
        }
        self._ensure_table()
    
    def _ensure_table(self):
        """Create ingested files table"""
        sqlite_manager.execute(f"""
            CREATE TABLE IF NOT EXISTS {self.db_table} (
                id TEXT PRIMARY KEY,
                file_path TEXT NOT NULL UNIQUE,
                file_type TEXT NOT NULL,
                file_size INTEGER,
                content_preview TEXT,
                full_content TEXT,
                metadata TEXT,
                ingested_at TEXT NOT NULL,
                processed INTEGER DEFAULT 0
            )
        """)
        
        sqlite_manager.execute(
            f"CREATE INDEX IF NOT EXISTS idx_file_type ON {self.db_table}(file_type)"
        )
        sqlite_manager.execute(
            f"CREATE INDEX IF NOT EXISTS idx_file_ingested ON {self.db_table}(ingested_at)"
        )
    
    def _generate_file_id(self, file_path: str) -> str:
        """Generate unique ID for file"""
        return hashlib.sha256(file_path.encode()).hexdigest()[:16]
    
    def _detect_file_type(self, file_path: Path) -> str:
        """Detect file type from extension"""
        extension = file_path.suffix.lower()
        return self.supported_types.get(extension, 'unknown')
    
    @monitor_performance("ingest_text_file")
    def ingest_text_file(self, file_path: Path) -> Dict[str, Any]:
        """Ingest plain text or markdown file"""
        try:
            content = file_path.read_text(encoding='utf-8', errors='ignore')
            
            # Extract metadata
            line_count = content.count('\n') + 1
            word_count = len(content.split())
            char_count = len(content)
            
            metadata = {
                'line_count': line_count,
                'word_count': word_count,
                'char_count': char_count,
                'encoding': 'utf-8'
            }
            
            return {
                'content': content,
                'metadata': metadata,
                'success': True
            }
            
        except Exception as e:
            logger.error("Text file ingestion failed", 
                        file_path=str(file_path), 
                        error=str(e))
            return {'success': False, 'error': str(e)}
    
    @monitor_performance("ingest_pdf")
    def ingest_pdf(self, file_path: Path) -> Dict[str, Any]:
        """Ingest PDF file"""
        if not PDF_AVAILABLE:
            return {
                'success': False,
                'error': 'PyPDF2 not installed'
            }
        
        try:
            content = ""
            metadata = {}
            
            with open(file_path, 'rb') as f:
                reader = PyPDF2.PdfReader(f)
                
                # Extract metadata
                metadata['page_count'] = len(reader.pages)
                
                if reader.metadata:
                    metadata['title'] = reader.metadata.get('/Title', '')
                    metadata['author'] = reader.metadata.get('/Author', '')
                    metadata['subject'] = reader.metadata.get('/Subject', '')
                    metadata['creator'] = reader.metadata.get('/Creator', '')
                
                # Extract text from all pages
                for page_num, page in enumerate(reader.pages):
                    try:
                        page_text = page.extract_text()
                        content += f"\n--- Page {page_num + 1} ---\n{page_text}"
                    except Exception as e:
                        logger.warning("PDF page extraction failed", 
                                     page=page_num, 
                                     error=str(e))
            
            metadata['word_count'] = len(content.split())
            metadata['char_count'] = len(content)
            
            return {
                'content': content,
                'metadata': metadata,
                'success': True
            }
            
        except Exception as e:
            logger.error("PDF ingestion failed", 
                        file_path=str(file_path), 
                        error=str(e))
            return {'success': False, 'error': str(e)}
    
    @monitor_performance("ingest_csv")
    def ingest_csv(self, file_path: Path) -> Dict[str, Any]:
        """Ingest CSV file"""
        try:
            if PANDAS_AVAILABLE:
                # Use pandas for better CSV handling
                df = pd.read_csv(file_path)
                
                metadata = {
                    'row_count': len(df),
                    'column_count': len(df.columns),
                    'columns': list(df.columns),
                    'dtypes': {col: str(dtype) for col, dtype in df.dtypes.items()}
                }
                
                # Convert to JSON for storage
                content = df.to_json(orient='records', indent=2)
                
                # Also store as text summary
                text_summary = f"CSV File: {file_path.name}\n"
                text_summary += f"Rows: {len(df)}, Columns: {len(df.columns)}\n"
                text_summary += f"Columns: {', '.join(df.columns)}\n\n"
                text_summary += "First 5 rows:\n"
                text_summary += df.head().to_string()
                
                metadata['summary'] = text_summary
                
            else:
                # Fallback to standard csv module
                rows = []
                with open(file_path, 'r', encoding='utf-8', errors='ignore') as f:
                    reader = csv.DictReader(f)
                    rows = list(reader)
                
                metadata = {
                    'row_count': len(rows),
                    'column_count': len(rows[0].keys()) if rows else 0,
                    'columns': list(rows[0].keys()) if rows else []
                }
                
                content = json.dumps(rows, indent=2)
            
            return {
                'content': content,
                'metadata': metadata,
                'success': True
            }
            
        except Exception as e:
            logger.error("CSV ingestion failed", 
                        file_path=str(file_path), 
                        error=str(e))
            return {'success': False, 'error': str(e)}
    
    @monitor_performance("ingest_json")
    def ingest_json(self, file_path: Path) -> Dict[str, Any]:
        """Ingest JSON file"""
        try:
            content = file_path.read_text(encoding='utf-8')
            data = json.loads(content)
            
            # Analyze structure
            metadata = {
                'type': type(data).__name__,
                'size': len(data) if isinstance(data, (list, dict)) else 1
            }
            
            if isinstance(data, dict):
                metadata['keys'] = list(data.keys())
            elif isinstance(data, list) and data and isinstance(data[0], dict):
                metadata['keys'] = list(data[0].keys())
            
            return {
                'content': content,
                'metadata': metadata,
                'success': True
            }
            
        except Exception as e:
            logger.error("JSON ingestion failed", 
                        file_path=str(file_path), 
                        error=str(e))
            return {'success': False, 'error': str(e)}
    
    @monitor_performance("ingest_file")
    async def ingest_file(self, file_path: Union[str, Path], 
                         store_full_content: bool = True) -> Optional[IngestedFile]:
        """Ingest a file and store in database"""
        
        file_path = Path(file_path)
        
        if not file_path.exists():
            logger.error("File not found", file_path=str(file_path))
            return None
        
        file_id = self._generate_file_id(str(file_path))
        
        # Check if already ingested
        existing = sqlite_manager.fetch_one(
            f"SELECT * FROM {self.db_table} WHERE id = ?",
            (file_id,)
        )
        
        if existing:
            logger.debug("File already ingested", file_path=str(file_path))
            return self._row_to_ingested_file(existing)
        
        # Detect file type
        file_type = self._detect_file_type(file_path)
        file_size = file_path.stat().st_size
        
        # Ingest based on type
        if file_type in ['text', 'markdown', 'log']:
            result = await asyncio.to_thread(self.ingest_text_file, file_path)
        elif file_type == 'pdf':
            result = await asyncio.to_thread(self.ingest_pdf, file_path)
        elif file_type == 'csv':
            result = await asyncio.to_thread(self.ingest_csv, file_path)
        elif file_type == 'json':
            result = await asyncio.to_thread(self.ingest_json, file_path)
        else:
            logger.warning("Unsupported file type", 
                         file_path=str(file_path), 
                         file_type=file_type)
            return None
        
        if not result.get('success'):
            logger.error("File ingestion failed", 
                        file_path=str(file_path), 
                        error=result.get('error'))
            return None
        
        content = result['content']
        metadata = result.get('metadata', {})
        
        # Create preview (first 500 chars)
        content_preview = content[:500] if content else ''
        
        # Store in database
        ingested_at = datetime.utcnow()
        
        sqlite_manager.execute(f"""
            INSERT INTO {self.db_table}
            (id, file_path, file_type, file_size, content_preview, 
             full_content, metadata, ingested_at, processed)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, 0)
        """, (
            file_id,
            str(file_path),
            file_type,
            file_size,
            content_preview,
            content if store_full_content else None,
            json.dumps(metadata),
            ingested_at.isoformat()
        ))
        
        logger.info("File ingested", 
                   file_path=str(file_path),
                   file_type=file_type,
                   file_size=file_size)
        
        ingested_file = IngestedFile(
            id=file_id,
            file_path=str(file_path),
            file_type=file_type,
            file_size=file_size,
            content_preview=content_preview,
            full_content=content if store_full_content else None,
            metadata=metadata,
            ingested_at=ingested_at,
            processed=False
        )
        
        return ingested_file
    
    def _row_to_ingested_file(self, row: tuple) -> IngestedFile:
        """Convert database row to IngestedFile"""
        return IngestedFile(
            id=row[0],
            file_path=row[1],
            file_type=row[2],
            file_size=row[3],
            content_preview=row[4],
            full_content=row[5],
            metadata=json.loads(row[6]) if row[6] else {},
            ingested_at=datetime.fromisoformat(row[7]),
            processed=bool(row[8])
        )
    
    async def ingest_directory(self, directory_path: Union[str, Path],
                              recursive: bool = True,
                              file_patterns: Optional[List[str]] = None) -> List[IngestedFile]:
        """Ingest all supported files in a directory"""
        
        directory_path = Path(directory_path)
        
        if not directory_path.is_dir():
            logger.error("Not a directory", path=str(directory_path))
            return []
        
        # Find files
        if recursive:
            files = list(directory_path.rglob('*'))
        else:
            files = list(directory_path.glob('*'))
        
        # Filter by patterns if provided
        if file_patterns:
            filtered_files = []
            for file in files:
                if file.is_file() and any(file.match(pattern) for pattern in file_patterns):
                    filtered_files.append(file)
            files = filtered_files
        else:
            # Filter by supported types
            files = [f for f in files if f.is_file() and f.suffix.lower() in self.supported_types]
        
        logger.info("Ingesting directory", 
                   directory=str(directory_path),
                   file_count=len(files))
        
        # Ingest files concurrently
        tasks = [self.ingest_file(file) for file in files]
        results = await asyncio.gather(*tasks, return_exceptions=True)
        
        ingested_files = []
        for result in results:
            if isinstance(result, IngestedFile):
                ingested_files.append(result)
            elif isinstance(result, Exception):
                logger.error("File ingestion failed", error=str(result))
        
        logger.info("Directory ingestion completed", 
                   total_files=len(files),
                   ingested=len(ingested_files))
        
        return ingested_files
    
    def get_ingested_files(self, file_type: Optional[str] = None,
                          limit: int = 50) -> List[IngestedFile]:
        """Get list of ingested files"""
        
        if file_type:
            query = f"""
                SELECT * FROM {self.db_table}
                WHERE file_type = ?
                ORDER BY ingested_at DESC
                LIMIT ?
            """
            rows = sqlite_manager.fetch_all(query, (file_type, limit))
        else:
            query = f"""
                SELECT * FROM {self.db_table}
                ORDER BY ingested_at DESC
                LIMIT ?
            """
            rows = sqlite_manager.fetch_all(query, (limit,))
        
        return [self._row_to_ingested_file(row) for row in rows]
    
    def get_file_content(self, file_id: str) -> Optional[str]:
        """Get full content of an ingested file"""
        result = sqlite_manager.fetch_one(
            f"SELECT full_content FROM {self.db_table} WHERE id = ?",
            (file_id,)
        )
        
        return result[0] if result else None
    
    def mark_as_processed(self, file_id: str):
        """Mark file as processed"""
        sqlite_manager.execute(
            f"UPDATE {self.db_table} SET processed = 1 WHERE id = ?",
            (file_id,)
        )
    
    def get_ingestion_stats(self) -> Dict[str, Any]:
        """Get statistics about ingested files"""
        
        total_files = sqlite_manager.fetch_one(
            f"SELECT COUNT(*) FROM {self.db_table}"
        )[0]
        
        by_type = sqlite_manager.fetch_all(
            f"""SELECT file_type, COUNT(*) as count 
               FROM {self.db_table} 
               GROUP BY file_type"""
        )
        
        total_size = sqlite_manager.fetch_one(
            f"SELECT SUM(file_size) FROM {self.db_table}"
        )[0] or 0
        
        processed_count = sqlite_manager.fetch_one(
            f"SELECT COUNT(*) FROM {self.db_table} WHERE processed = 1"
        )[0]
        
        return {
            'total_files': total_files,
            'by_type': {row[0]: row[1] for row in by_type},
            'total_size_bytes': total_size,
            'total_size_mb': round(total_size / (1024 * 1024), 2),
            'processed_files': processed_count,
            'unprocessed_files': total_files - processed_count
        }


# Utility functions
async def ingest_file_quick(file_path: str) -> Optional[IngestedFile]:
    """Quick function to ingest a single file"""
    ingester = FileIngester()
    return await ingester.ingest_file(file_path)


async def ingest_directory_quick(directory_path: str, recursive: bool = True) -> List[IngestedFile]:
    """Quick function to ingest a directory"""
    ingester = FileIngester()
    return await ingester.ingest_directory(directory_path, recursive=recursive)


# Export instance
file_ingester = FileIngester()
