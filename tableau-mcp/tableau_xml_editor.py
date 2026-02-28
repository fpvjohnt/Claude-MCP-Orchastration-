#!/usr/bin/env python3
"""
Tableau XML Editor Module
Provides functions to safely manipulate Tableau workbook XML files
"""

import os
import shutil
import zipfile
import tempfile
import xml.etree.ElementTree as ET
from datetime import datetime
from typing import Dict, List, Tuple, Optional
from collections import defaultdict


class TableauWorkbookEditor:
    """Main class for editing Tableau workbook files"""
    
    def __init__(self, file_path: str, backup_dir: str = None):
        """
        Initialize the editor with a workbook file
        
        Args:
            file_path: Path to .twb or .twbx file
            backup_dir: Directory to store backups (defaults to version control dir)
        """
        self.file_path = file_path
        self.is_twbx = file_path.endswith('.twbx')
        self.backup_dir = backup_dir or "/Users/nrjs/Documents/Tableau_PowerAgent/Version_Control/"
        self.temp_dir = None
        self.xml_tree = None
        self.xml_root = None
        
    def load(self) -> bool:
        """Load and parse the workbook XML"""
        try:
            if self.is_twbx:
                # Extract .twbx (it's a ZIP file)
                self.temp_dir = tempfile.mkdtemp()
                with zipfile.ZipFile(self.file_path, 'r') as zip_ref:
                    zip_ref.extractall(self.temp_dir)
                
                # Find the .twb file inside
                twb_files = [f for f in os.listdir(self.temp_dir) if f.endswith('.twb')]
                if not twb_files:
                    return False
                
                twb_path = os.path.join(self.temp_dir, twb_files[0])
                self.xml_tree = ET.parse(twb_path)
            else:
                # Direct .twb file
                self.xml_tree = ET.parse(self.file_path)
            
            self.xml_root = self.xml_tree.getroot()
            return True
            
        except Exception as e:
            print(f"Error loading workbook: {e}")
            return False
    
    def save(self, output_path: str = None, create_backup: bool = True) -> Tuple[bool, str]:
        """
        Save the modified workbook
        
        Args:
            output_path: Where to save (defaults to original path)
            create_backup: Whether to create backup first
            
        Returns:
            (success, message)
        """
        try:
            output_path = output_path or self.file_path
            
            # Create backup if requested
            backup_path = None
            if create_backup and os.path.exists(output_path):
                backup_path = self.create_backup(output_path)
            
            if self.is_twbx:
                # Save XML back to temp directory
                twb_files = [f for f in os.listdir(self.temp_dir) if f.endswith('.twb')]
                twb_path = os.path.join(self.temp_dir, twb_files[0])
                self.xml_tree.write(twb_path, encoding='utf-8', xml_declaration=True)
                
                # Repackage as .twbx
                with zipfile.ZipFile(output_path, 'w', zipfile.ZIP_DEFLATED) as zipf:
                    for root, dirs, files in os.walk(self.temp_dir):
                        for file in files:
                            file_path = os.path.join(root, file)
                            arcname = os.path.relpath(file_path, self.temp_dir)
                            zipf.write(file_path, arcname)
            else:
                # Direct .twb save
                self.xml_tree.write(output_path, encoding='utf-8', xml_declaration=True)
            
            backup_msg = f" (backup: {backup_path})" if backup_path else ""
            return True, f"Saved successfully{backup_msg}"
            
        except Exception as e:
            return False, f"Error saving: {e}"
    
    def create_backup(self, file_path: str) -> str:
        """Create a timestamped backup of the file"""
        os.makedirs(self.backup_dir, exist_ok=True)
        
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        filename = os.path.basename(file_path)
        name, ext = os.path.splitext(filename)
        backup_filename = f"{name}_backup_{timestamp}{ext}"
        backup_path = os.path.join(self.backup_dir, backup_filename)
        
        shutil.copy2(file_path, backup_path)
        return backup_path
    
    def cleanup(self):
        """Clean up temporary files"""
        if self.temp_dir and os.path.exists(self.temp_dir):
            shutil.rmtree(self.temp_dir)
    
    def __enter__(self):
        """Context manager entry"""
        self.load()
        return self
    
    def __exit__(self, exc_type, exc_val, exc_tb):
        """Context manager exit"""
        self.cleanup()
    
    # ===== Data Source Operations =====
    
    def get_all_datasources(self) -> List[ET.Element]:
        """Get all datasource elements"""
        return self.xml_root.findall(".//datasource")
    
    def get_datasource_by_name(self, name: str) -> Optional[ET.Element]:
        """Find a datasource by name"""
        for ds in self.get_all_datasources():
            if ds.get('name') == name:
                return ds
        return None
    
    def find_duplicate_datasources(self) -> Dict[str, List[str]]:
        """
        Find duplicate datasources by analyzing connections and structure
        
        Returns:
            Dictionary mapping base name to list of duplicate names
        """
        datasources = self.get_all_datasources()
        
        # Group federated datasources by pattern
        federated_groups = defaultdict(list)
        
        for ds in datasources:
            name = ds.get('name', '')
            
            # Skip Parameters pseudo-datasource
            if name == 'Parameters':
                continue
            
            # Group federated datasources
            if name.startswith('federated.'):
                # Extract base hash (before copy suffix)
                base = name.split(' (copy')[0]
                federated_groups[base].append(name)
        
        # Only return groups with duplicates
        duplicates = {k: v for k, v in federated_groups.items() if len(v) > 1}
        
        return duplicates
    
    def get_datasource_usage(self, datasource_name: str) -> List[str]:
        """
        Find all worksheets/dashboards using a datasource
        
        Returns:
            List of worksheet/dashboard names
        """
        usage = []
        
        # Check worksheets
        for worksheet in self.xml_root.findall(".//worksheet"):
            # Check if worksheet references this datasource
            for datasource_dep in worksheet.findall(".//datasource-dependencies"):
                if datasource_dep.get('datasource') == datasource_name:
                    usage.append(worksheet.get('name'))
                    break
        
        return usage
    
    def remove_datasource(self, datasource_name: str) -> bool:
        """Remove a datasource from the workbook"""
        datasources = self.xml_root.find('datasources')
        if datasources is None:
            return False
        
        for ds in datasources.findall('datasource'):
            if ds.get('name') == datasource_name:
                datasources.remove(ds)
                return True
        
        return False
    
    def replace_datasource_references(self, old_name: str, new_name: str) -> int:
        """
        Replace all references to a datasource with a new name
        
        Returns:
            Number of references updated
        """
        count = 0
        
        # Update worksheet datasource dependencies
        for dep in self.xml_root.findall(".//datasource-dependencies"):
            if dep.get('datasource') == old_name:
                dep.set('datasource', new_name)
                count += 1
        
        # Update column references
        for col in self.xml_root.findall(".//column"):
            datatype = col.get('datatype')
            caption = col.get('caption', '')
            
            # Check if column references old datasource
            if f"[{old_name}]" in str(col.get('name', '')):
                old_col_name = col.get('name')
                new_col_name = old_col_name.replace(f"[{old_name}]", f"[{new_name}]")
                col.set('name', new_col_name)
                count += 1
        
        return count
    
    # ===== Worksheet Operations =====
    
    def get_all_worksheets(self) -> List[ET.Element]:
        """Get all worksheet elements"""
        return self.xml_root.findall(".//worksheet")
    
    def get_worksheet_by_name(self, name: str) -> Optional[ET.Element]:
        """Find a worksheet by name"""
        for ws in self.get_all_worksheets():
            if ws.get('name') == name:
                return ws
        return None
    
    def rename_worksheet(self, old_name: str, new_name: str) -> bool:
        """Rename a worksheet"""
        worksheet = self.get_worksheet_by_name(old_name)
        if worksheet:
            worksheet.set('name', new_name)
            return True
        return False
    
    def remove_worksheet(self, name: str) -> bool:
        """Remove a worksheet from the workbook"""
        worksheets = self.xml_root.find('worksheets')
        if worksheets is None:
            return False
        
        for ws in worksheets.findall('worksheet'):
            if ws.get('name') == name:
                worksheets.remove(ws)
                return True
        
        return False
    
    # ===== Dashboard Operations =====
    
    def get_all_dashboards(self) -> List[ET.Element]:
        """Get all dashboard elements"""
        return self.xml_root.findall(".//dashboard")
    
    def get_dashboard_by_name(self, name: str) -> Optional[ET.Element]:
        """Find a dashboard by name"""
        for db in self.get_all_dashboards():
            if db.get('name') == name:
                return db
        return None
    
    def create_dashboard(self, name: str, size: str = "automatic") -> ET.Element:
        """
        Create a new dashboard
        
        Args:
            name: Dashboard name
            size: "automatic", "fixed", "tablet", "phone"
            
        Returns:
            The created dashboard element
        """
        # Get or create dashboards container
        dashboards = self.xml_root.find('dashboards')
        if dashboards is None:
            dashboards = ET.SubElement(self.xml_root, 'dashboards')
        
        # Create dashboard element
        dashboard = ET.SubElement(dashboards, 'dashboard')
        dashboard.set('name', name)
        
        # Add style element
        ET.SubElement(dashboard, 'style')
        
        # Add size element based on type
        size_elem = ET.SubElement(dashboard, 'size')
        if size == "fixed":
            size_elem.set('maxheight', '1080')
            size_elem.set('maxwidth', '1920')
            size_elem.set('minheight', '1080')
            size_elem.set('minwidth', '1920')
        elif size == "tablet":
            size_elem.set('maxheight', '1024')
            size_elem.set('maxwidth', '768')
            size_elem.set('minheight', '1024')
            size_elem.set('minwidth', '768')
        elif size == "phone":
            size_elem.set('maxheight', '812')
            size_elem.set('maxwidth', '375')
            size_elem.set('minheight', '812')
            size_elem.set('minwidth', '375')
        # automatic doesn't need specific size attributes
        
        # Add zones container
        ET.SubElement(dashboard, 'zones')
        
        return dashboard
    
    def add_worksheet_to_dashboard(self, dashboard_name: str, worksheet_name: str, 
                                   position: str = "top", width: int = 1000, 
                                   height: int = 500, x: int = 0, y: int = 0) -> bool:
        """
        Add a worksheet to a dashboard
        
        Args:
            dashboard_name: Target dashboard
            worksheet_name: Worksheet to add
            position: Layout hint (not used for explicit positioning)
            width: Width in pixels
            height: Height in pixels
            x: X position (for floating)
            y: Y position (for floating)
        """
        dashboard = self.get_dashboard_by_name(dashboard_name)
        if not dashboard:
            return False
        
        zones = dashboard.find('zones')
        if zones is None:
            zones = ET.SubElement(dashboard, 'zones')
        
        # Create zone element
        zone = ET.SubElement(zones, 'zone')
        zone.set('name', worksheet_name)
        zone.set('h', str(height))
        zone.set('w', str(width))
        zone.set('x', str(x))
        zone.set('y', str(y))
        
        return True
    
    def rename_dashboard(self, old_name: str, new_name: str) -> bool:
        """Rename a dashboard"""
        dashboard = self.get_dashboard_by_name(old_name)
        if dashboard:
            dashboard.set('name', new_name)
            return True
        return False
    
    def remove_dashboard(self, name: str) -> bool:
        """Remove a dashboard from the workbook"""
        dashboards = self.xml_root.find('dashboards')
        if dashboards is None:
            return False
        
        for db in dashboards.findall('dashboard'):
            if db.get('name') == name:
                dashboards.remove(db)
                return True
        
        return False


# ===== Standalone Helper Functions =====

def analyze_datasource_duplicates(file_path: str) -> Dict:
    """
    Analyze a workbook for duplicate datasources
    
    Returns detailed report with recommendations
    """
    with TableauWorkbookEditor(file_path) as editor:
        duplicates = editor.find_duplicate_datasources()
        
        report = {
            "file": file_path,
            "total_datasources": len(editor.get_all_datasources()),
            "duplicate_groups": {},
            "recommendations": []
        }
        
        for base_name, duplicate_names in duplicates.items():
            usage_info = {}
            for ds_name in duplicate_names:
                usage = editor.get_datasource_usage(ds_name)
                usage_info[ds_name] = {
                    "usage_count": len(usage),
                    "used_by": usage
                }
            
            report["duplicate_groups"][base_name] = {
                "count": len(duplicate_names),
                "datasources": duplicate_names,
                "usage": usage_info
            }
            
            # Add recommendation
            # Choose datasource with most usage as primary
            primary = max(usage_info.items(), key=lambda x: x[1]["usage_count"])
            report["recommendations"].append({
                "group": base_name,
                "action": "consolidate",
                "keep": primary[0],
                "remove": [ds for ds in duplicate_names if ds != primary[0]]
            })
        
        return report


def consolidate_datasources(file_path: str, datasource_group: List[str], 
                           primary_datasource: str = None, 
                           dry_run: bool = True) -> Dict:
    """
    Consolidate duplicate datasources into one
    
    Args:
        file_path: Path to workbook
        datasource_group: List of datasource names to merge
        primary_datasource: Which one to keep (auto-select if None)
        dry_run: If True, only preview changes
        
    Returns:
        Report of changes made
    """
    report = {
        "dry_run": dry_run,
        "primary_datasource": primary_datasource,
        "datasources_to_remove": [],
        "references_updated": 0,
        "worksheets_affected": [],
        "backup_path": None,
        "success": False
    }
    
    with TableauWorkbookEditor(file_path) as editor:
        # Auto-select primary if not provided
        if not primary_datasource:
            usage_counts = {}
            for ds_name in datasource_group:
                usage_counts[ds_name] = len(editor.get_datasource_usage(ds_name))
            primary_datasource = max(usage_counts.items(), key=lambda x: x[1])[0]
            report["primary_datasource"] = primary_datasource
        
        # Remove primary from removal list
        datasources_to_remove = [ds for ds in datasource_group if ds != primary_datasource]
        report["datasources_to_remove"] = datasources_to_remove
        
        if not dry_run:
            # Replace all references
            for ds_name in datasources_to_remove:
                affected = editor.get_datasource_usage(ds_name)
                report["worksheets_affected"].extend(affected)
                
                ref_count = editor.replace_datasource_references(ds_name, primary_datasource)
                report["references_updated"] += ref_count
                
                # Remove the datasource
                editor.remove_datasource(ds_name)
            
            # Save with backup
            success, message = editor.save(create_backup=True)
            report["success"] = success
            report["message"] = message
            
            if "backup:" in message:
                report["backup_path"] = message.split("backup: ")[1].rstrip(")")
        else:
            # Dry run - just count references
            for ds_name in datasources_to_remove:
                affected = editor.get_datasource_usage(ds_name)
                report["worksheets_affected"].extend(affected)
                
                # Count references (without actually changing)
                for dep in editor.xml_root.findall(".//datasource-dependencies"):
                    if dep.get('datasource') == ds_name:
                        report["references_updated"] += 1
            
            report["message"] = "Dry run completed - no changes made"
    
    return report


def optimize_workbook(file_path: str, optimization_level: str = "moderate", 
                     preview_only: bool = True) -> Dict:
    """
    Comprehensive workbook optimization
    
    Args:
        file_path: Path to workbook
        optimization_level: "conservative", "moderate", "aggressive"
        preview_only: If True, only preview changes
        
    Returns:
        Report of all optimizations performed
    """
    report = {
        "preview_only": preview_only,
        "optimization_level": optimization_level,
        "actions": [],
        "datasources_before": 0,
        "datasources_after": 0,
        "worksheets_before": 0,
        "worksheets_after": 0,
        "backup_path": None,
        "success": False
    }
    
    with TableauWorkbookEditor(file_path) as editor:
        report["datasources_before"] = len(editor.get_all_datasources())
        report["worksheets_before"] = len(editor.get_all_worksheets())
        
        # Step 1: Consolidate duplicate datasources
        duplicates = editor.find_duplicate_datasources()
        if duplicates:
            for base_name, duplicate_names in duplicates.items():
                if len(duplicate_names) > 1:
                    # Find most-used datasource
                    usage_counts = {}
                    for ds_name in duplicate_names:
                        usage_counts[ds_name] = len(editor.get_datasource_usage(ds_name))
                    
                    primary = max(usage_counts.items(), key=lambda x: x[1])[0]
                    to_remove = [ds for ds in duplicate_names if ds != primary]
                    
                    if not preview_only:
                        # Actually consolidate
                        for ds_name in to_remove:
                            editor.replace_datasource_references(ds_name, primary)
                            editor.remove_datasource(ds_name)
                    
                    report["actions"].append({
                        "type": "consolidate_datasources",
                        "group": base_name,
                        "kept": primary,
                        "removed": len(to_remove)
                    })
        
        # Step 2: Remove unused datasources
        all_datasources = editor.get_all_datasources()
        unused = []
        for ds in all_datasources:
            ds_name = ds.get('name')
            if ds_name and ds_name != 'Parameters':
                usage = editor.get_datasource_usage(ds_name)
                if len(usage) == 0:
                    unused.append(ds_name)
                    if not preview_only:
                        editor.remove_datasource(ds_name)
        
        if unused:
            report["actions"].append({
                "type": "remove_unused_datasources",
                "count": len(unused),
                "datasources": unused
            })
        
        # Step 3: Find and optionally remove unused worksheets
        if optimization_level in ["moderate", "aggressive"]:
            all_worksheets = editor.get_all_worksheets()
            dashboards = editor.get_all_dashboards()
            
            # Find worksheets used in dashboards
            used_worksheets = set()
            for dashboard in dashboards:
                zones = dashboard.findall(".//zone")
                for zone in zones:
                    ws_name = zone.get('name')
                    if ws_name:
                        used_worksheets.add(ws_name)
            
            unused_worksheets = []
            for ws in all_worksheets:
                ws_name = ws.get('name')
                if ws_name and ws_name not in used_worksheets:
                    # Skip "Sheet XX" style names in aggressive mode
                    if optimization_level == "aggressive" and ws_name.startswith("Sheet "):
                        unused_worksheets.append(ws_name)
                        if not preview_only:
                            editor.remove_worksheet(ws_name)
            
            if unused_worksheets:
                report["actions"].append({
                    "type": "remove_unused_worksheets",
                    "count": len(unused_worksheets),
                    "worksheets": unused_worksheets
                })
        
        report["datasources_after"] = len(editor.get_all_datasources())
        report["worksheets_after"] = len(editor.get_all_worksheets())
        
        # Save if not preview
        if not preview_only and report["actions"]:
            success, message = editor.save(create_backup=True)
            report["success"] = success
            report["message"] = message
            
            if "backup:" in message:
                report["backup_path"] = message.split("backup: ")[1].rstrip(")")
        else:
            report["message"] = "Preview completed - no changes made"
    
    return report
