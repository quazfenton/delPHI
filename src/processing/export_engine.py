"""
delPHI Oracle - Export Engine
Exports data in various formats for portability and analysis
"""

import asyncio
from typing import List, Dict, Optional, Any, Union
from datetime import datetime
from pathlib import Path
from dataclasses import dataclass, asdict
import json
import csv

try:
    import pyarrow as pa
    import pyarrow.parquet as pq
    PARQUET_AVAILABLE = True
except ImportError:
    PARQUET_AVAILABLE = False

from ..core.config import config
from ..core.logging import logger, monitor_performance, ProcessingError


@dataclass
class ExportJob:
    """Represents an export job"""
    job_id: str
    format: str
    output_path: str
    record_count: int
    file_size: int
    created_at: datetime
    completed: bool


class ExportEngine:
    """Exports data in multiple formats"""
    
    def __init__(self, export_dir: Optional[Path] = None):
        self.export_dir = export_dir or Path(config.get('export_dir', 'exports'))
        self.export_dir.mkdir(parents=True, exist_ok=True)
        
        self.supported_formats = ['json', 'jsonl', 'csv', 'markdown', 'html']
        if PARQUET_AVAILABLE:
            self.supported_formats.append('parquet')
    
    def _generate_filename(self, base_name: str, format: str) -> Path:
        """Generate unique filename for export"""
        timestamp = datetime.utcnow().strftime('%Y%m%d_%H%M%S')
        filename = f"{base_name}_{timestamp}.{format}"
        return self.export_dir / filename
    
    @monitor_performance("export_json")
    def export_json(self, data: Union[List[Dict], Dict], 
                   output_path: Path,
                   indent: int = 2) -> int:
        """Export data as JSON"""
        try:
            with open(output_path, 'w', encoding='utf-8') as f:
                json.dump(data, f, indent=indent, ensure_ascii=False, default=str)
            
            file_size = output_path.stat().st_size
            record_count = len(data) if isinstance(data, list) else 1
            
            logger.info("JSON export completed", 
                       output_path=str(output_path),
                       records=record_count,
                       size_bytes=file_size)
            
            return file_size
            
        except Exception as e:
            logger.error("JSON export failed", error=str(e))
            raise ProcessingError(f"JSON export failed: {str(e)}")
    
    @monitor_performance("export_jsonl")
    def export_jsonl(self, data: List[Dict], output_path: Path) -> int:
        """Export data as JSON Lines (one JSON object per line)"""
        try:
            with open(output_path, 'w', encoding='utf-8') as f:
                for item in data:
                    json.dump(item, f, ensure_ascii=False, default=str)
                    f.write('\n')
            
            file_size = output_path.stat().st_size
            
            logger.info("JSONL export completed", 
                       output_path=str(output_path),
                       records=len(data),
                       size_bytes=file_size)
            
            return file_size
            
        except Exception as e:
            logger.error("JSONL export failed", error=str(e))
            raise ProcessingError(f"JSONL export failed: {str(e)}")
    
    @monitor_performance("export_csv")
    def export_csv(self, data: List[Dict], output_path: Path) -> int:
        """Export data as CSV"""
        try:
            if not data:
                raise ProcessingError("No data to export")
            
            # Get all unique keys from all records
            fieldnames = set()
            for item in data:
                fieldnames.update(item.keys())
            fieldnames = sorted(list(fieldnames))
            
            with open(output_path, 'w', newline='', encoding='utf-8') as f:
                writer = csv.DictWriter(f, fieldnames=fieldnames)
                writer.writeheader()
                
                for item in data:
                    # Convert complex types to strings
                    row = {}
                    for key, value in item.items():
                        if isinstance(value, (dict, list)):
                            row[key] = json.dumps(value)
                        else:
                            row[key] = value
                    writer.writerow(row)
            
            file_size = output_path.stat().st_size
            
            logger.info("CSV export completed", 
                       output_path=str(output_path),
                       records=len(data),
                       size_bytes=file_size)
            
            return file_size
            
        except Exception as e:
            logger.error("CSV export failed", error=str(e))
            raise ProcessingError(f"CSV export failed: {str(e)}")
    
    @monitor_performance("export_markdown")
    def export_markdown(self, data: List[Dict], output_path: Path,
                       title: Optional[str] = None) -> int:
        """Export data as Markdown table"""
        try:
            if not data:
                raise ProcessingError("No data to export")
            
            with open(output_path, 'w', encoding='utf-8') as f:
                # Write title if provided
                if title:
                    f.write(f"# {title}\n\n")
                    f.write(f"*Generated: {datetime.utcnow().isoformat()}*\n\n")
                
                # Get all keys
                keys = list(data[0].keys())
                
                # Write header
                f.write("| " + " | ".join(keys) + " |\n")
                f.write("| " + " | ".join(["---"] * len(keys)) + " |\n")
                
                # Write rows
                for item in data:
                    row_values = []
                    for key in keys:
                        value = item.get(key, '')
                        # Convert to string and escape pipes
                        if isinstance(value, (dict, list)):
                            value = json.dumps(value)
                        value_str = str(value).replace('|', '\\|').replace('\n', ' ')
                        # Truncate long values
                        if len(value_str) > 100:
                            value_str = value_str[:97] + '...'
                        row_values.append(value_str)
                    
                    f.write("| " + " | ".join(row_values) + " |\n")
                
                # Write summary
                f.write(f"\n\n**Total Records:** {len(data)}\n")
            
            file_size = output_path.stat().st_size
            
            logger.info("Markdown export completed", 
                       output_path=str(output_path),
                       records=len(data),
                       size_bytes=file_size)
            
            return file_size
            
        except Exception as e:
            logger.error("Markdown export failed", error=str(e))
            raise ProcessingError(f"Markdown export failed: {str(e)}")
    
    @monitor_performance("export_html")
    def export_html(self, data: List[Dict], output_path: Path,
                   title: Optional[str] = None) -> int:
        """Export data as HTML table"""
        try:
            if not data:
                raise ProcessingError("No data to export")
            
            with open(output_path, 'w', encoding='utf-8') as f:
                # Write HTML header
                f.write("<!DOCTYPE html>\n<html>\n<head>\n")
                f.write("<meta charset='utf-8'>\n")
                f.write(f"<title>{title or 'Data Export'}</title>\n")
                f.write("<style>\n")
                f.write("body { font-family: Arial, sans-serif; margin: 20px; }\n")
                f.write("table { border-collapse: collapse; width: 100%; }\n")
                f.write("th, td { border: 1px solid #ddd; padding: 8px; text-align: left; }\n")
                f.write("th { background-color: #4CAF50; color: white; }\n")
                f.write("tr:nth-child(even) { background-color: #f2f2f2; }\n")
                f.write("</style>\n</head>\n<body>\n")
                
                if title:
                    f.write(f"<h1>{title}</h1>\n")
                    f.write(f"<p><em>Generated: {datetime.utcnow().isoformat()}</em></p>\n")
                
                # Write table
                f.write("<table>\n<thead>\n<tr>\n")
                
                keys = list(data[0].keys())
                for key in keys:
                    f.write(f"<th>{key}</th>\n")
                
                f.write("</tr>\n</thead>\n<tbody>\n")
                
                for item in data:
                    f.write("<tr>\n")
                    for key in keys:
                        value = item.get(key, '')
                        if isinstance(value, (dict, list)):
                            value = json.dumps(value)
                        value_str = str(value).replace('<', '&lt;').replace('>', '&gt;')
                        f.write(f"<td>{value_str}</td>\n")
                    f.write("</tr>\n")
                
                f.write("</tbody>\n</table>\n")
                f.write(f"<p><strong>Total Records:</strong> {len(data)}</p>\n")
                f.write("</body>\n</html>")
            
            file_size = output_path.stat().st_size
            
            logger.info("HTML export completed", 
                       output_path=str(output_path),
                       records=len(data),
                       size_bytes=file_size)
            
            return file_size
            
        except Exception as e:
            logger.error("HTML export failed", error=str(e))
            raise ProcessingError(f"HTML export failed: {str(e)}")
    
    @monitor_performance("export_parquet")
    def export_parquet(self, data: List[Dict], output_path: Path) -> int:
        """Export data as Parquet (columnar format for analytics)"""
        if not PARQUET_AVAILABLE:
            raise ProcessingError("PyArrow not installed, cannot export to Parquet")
        
        try:
            if not data:
                raise ProcessingError("No data to export")
            
            # Convert to PyArrow table
            table = pa.Table.from_pylist(data)
            
            # Write to Parquet
            pq.write_table(table, output_path, compression='snappy')
            
            file_size = output_path.stat().st_size
            
            logger.info("Parquet export completed", 
                       output_path=str(output_path),
                       records=len(data),
                       size_bytes=file_size)
            
            return file_size
            
        except Exception as e:
            logger.error("Parquet export failed", error=str(e))
            raise ProcessingError(f"Parquet export failed: {str(e)}")
    
    @monitor_performance("export_data")
    async def export_data(self, data: Union[List[Dict], Dict],
                         format: str,
                         base_name: str = 'export',
                         title: Optional[str] = None) -> ExportJob:
        """Export data in specified format"""
        
        if format not in self.supported_formats:
            raise ProcessingError(f"Unsupported format: {format}. Supported: {self.supported_formats}")
        
        # Generate output path
        output_path = self._generate_filename(base_name, format)
        
        # Ensure data is a list for most formats
        if format != 'json' and isinstance(data, dict):
            data = [data]
        
        # Export based on format
        if format == 'json':
            file_size = await asyncio.to_thread(self.export_json, data, output_path)
        elif format == 'jsonl':
            file_size = await asyncio.to_thread(self.export_jsonl, data, output_path)
        elif format == 'csv':
            file_size = await asyncio.to_thread(self.export_csv, data, output_path)
        elif format == 'markdown':
            file_size = await asyncio.to_thread(self.export_markdown, data, output_path, title)
        elif format == 'html':
            file_size = await asyncio.to_thread(self.export_html, data, output_path, title)
        elif format == 'parquet':
            file_size = await asyncio.to_thread(self.export_parquet, data, output_path)
        else:
            raise ProcessingError(f"Format {format} not implemented")
        
        record_count = len(data) if isinstance(data, list) else 1
        
        job = ExportJob(
            job_id=output_path.stem,
            format=format,
            output_path=str(output_path),
            record_count=record_count,
            file_size=file_size,
            created_at=datetime.utcnow(),
            completed=True
        )
        
        logger.info("Export completed", 
                   format=format,
                   records=record_count,
                   output=str(output_path))
        
        return job
    
    async def export_multi_format(self, data: Union[List[Dict], Dict],
                                  formats: List[str],
                                  base_name: str = 'export',
                                  title: Optional[str] = None) -> List[ExportJob]:
        """Export data in multiple formats simultaneously"""
        
        tasks = [
            self.export_data(data, format, base_name, title)
            for format in formats
        ]
        
        results = await asyncio.gather(*tasks, return_exceptions=True)
        
        jobs = []
        for result in results:
            if isinstance(result, ExportJob):
                jobs.append(result)
            elif isinstance(result, Exception):
                logger.error("Multi-format export failed for one format", error=str(result))
        
        logger.info("Multi-format export completed", 
                   formats=len(formats),
                   successful=len(jobs))
        
        return jobs
    
    def list_exports(self, format: Optional[str] = None) -> List[Dict[str, Any]]:
        """List all export files"""
        
        exports = []
        
        if format:
            pattern = f"*.{format}"
        else:
            pattern = "*.*"
        
        for file_path in self.export_dir.glob(pattern):
            if file_path.is_file():
                stat = file_path.stat()
                exports.append({
                    'filename': file_path.name,
                    'format': file_path.suffix[1:],
                    'size_bytes': stat.st_size,
                    'size_mb': round(stat.st_size / (1024 * 1024), 2),
                    'created': datetime.fromtimestamp(stat.st_ctime).isoformat(),
                    'modified': datetime.fromtimestamp(stat.st_mtime).isoformat()
                })
        
        # Sort by creation time, newest first
        exports.sort(key=lambda x: x['created'], reverse=True)
        
        return exports
    
    def get_export_stats(self) -> Dict[str, Any]:
        """Get statistics about exports"""
        
        exports = self.list_exports()
        
        total_size = sum(e['size_bytes'] for e in exports)
        by_format = {}
        
        for export in exports:
            format = export['format']
            if format not in by_format:
                by_format[format] = {'count': 0, 'total_size': 0}
            by_format[format]['count'] += 1
            by_format[format]['total_size'] += export['size_bytes']
        
        return {
            'total_exports': len(exports),
            'total_size_bytes': total_size,
            'total_size_mb': round(total_size / (1024 * 1024), 2),
            'by_format': by_format,
            'supported_formats': self.supported_formats
        }


# Utility functions
async def quick_export(data: Union[List[Dict], Dict], 
                      format: str = 'json',
                      base_name: str = 'export') -> str:
    """Quick function to export data"""
    engine = ExportEngine()
    job = await engine.export_data(data, format, base_name)
    return job.output_path


async def export_to_all_formats(data: Union[List[Dict], Dict],
                                base_name: str = 'export') -> List[str]:
    """Export data to all supported formats"""
    engine = ExportEngine()
    jobs = await engine.export_multi_format(
        data,
        engine.supported_formats,
        base_name
    )
    return [job.output_path for job in jobs]


# Export instance
export_engine = ExportEngine()
