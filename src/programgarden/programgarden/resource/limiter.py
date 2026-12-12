
from typing import Optional, Dict, Any, List, Tuple
import logging

from programgarden_core.models.resource import ResourceUsage, ResourceLimits

logger = logging.getLogger("programgarden.resource.limiter")


class ResourceLimiter:
    
    def __init__(self, limits: Optional[ResourceLimits] = None):
        if limits is None:
            self._limits = ResourceLimits.auto_detect()
            logger.debug(f"Auto-detected limits: workers={self._limits.max_workers}")
        else:
            self._limits = limits
            logger.debug(f"Using provided limits: cpu={limits.max_cpu_percent}%, mem={limits.max_memory_percent}%")
    
    @classmethod
    def from_auto_detect(cls) -> "ResourceLimiter":
        return cls(limits=ResourceLimits.auto_detect())
    
    @classmethod
    def from_json(cls, config: Dict[str, Any]) -> "ResourceLimiter":
        if not config:
            return cls.from_auto_detect()
        
        limits = ResourceLimits(**config)
        return cls(limits)
    
    @property
    def limits(self) -> ResourceLimits:
        return self._limits
    
    def is_within_limits(self, usage: ResourceUsage) -> bool:
        return self.get_violation(usage) is None
    
    def get_violation(self, usage: ResourceUsage) -> Optional[str]:
        violations = []
        
        if usage.cpu_percent > self._limits.max_cpu_percent:
            violations.append(
                f"CPU {usage.cpu_percent:.1f}% > {self._limits.max_cpu_percent}%"
            )
        
        if usage.memory_percent > self._limits.max_memory_percent:
            violations.append(
                f"Memory {usage.memory_percent:.1f}% > {self._limits.max_memory_percent}%"
            )
        
        if self._limits.max_memory_mb is not None:
            if usage.memory_used_mb > self._limits.max_memory_mb:
                violations.append(
                    f"Memory {usage.memory_used_mb:.0f}MB > {self._limits.max_memory_mb}MB"
                )
        
        if usage.disk_percent > self._limits.max_disk_percent:
            violations.append(
                f"Disk {usage.disk_percent:.1f}% > {self._limits.max_disk_percent}%"
            )
        
        if usage.active_workers > self._limits.max_workers:
            violations.append(
                f"Workers {usage.active_workers} > {self._limits.max_workers}"
            )
        
        if usage.pending_tasks > self._limits.max_pending_tasks:
            violations.append(
                f"Pending {usage.pending_tasks} > {self._limits.max_pending_tasks}"
            )
        
        if violations:
            return "; ".join(violations)
        return None
    
    def get_violations_detailed(self, usage: ResourceUsage) -> List[Dict[str, Any]]:
        violations = []
        
        if usage.cpu_percent > self._limits.max_cpu_percent:
            violations.append({
                "resource": "cpu",
                "current": usage.cpu_percent,
                "limit": self._limits.max_cpu_percent,
                "severity": self._calculate_severity(
                    usage.cpu_percent, self._limits.max_cpu_percent
                ),
            })
        
        if usage.memory_percent > self._limits.max_memory_percent:
            violations.append({
                "resource": "memory_percent",
                "current": usage.memory_percent,
                "limit": self._limits.max_memory_percent,
                "severity": self._calculate_severity(
                    usage.memory_percent, self._limits.max_memory_percent
                ),
            })
        
        if self._limits.max_memory_mb and usage.memory_used_mb > self._limits.max_memory_mb:
            violations.append({
                "resource": "memory_mb",
                "current": usage.memory_used_mb,
                "limit": self._limits.max_memory_mb,
                "severity": self._calculate_severity(
                    usage.memory_used_mb, self._limits.max_memory_mb
                ),
            })
        
        if usage.disk_percent > self._limits.max_disk_percent:
            violations.append({
                "resource": "disk",
                "current": usage.disk_percent,
                "limit": self._limits.max_disk_percent,
                "severity": self._calculate_severity(
                    usage.disk_percent, self._limits.max_disk_percent
                ),
            })
        
        if usage.active_workers > self._limits.max_workers:
            violations.append({
                "resource": "workers",
                "current": usage.active_workers,
                "limit": self._limits.max_workers,
                "severity": "high",
            })
        
        return violations
    
    def _calculate_severity(self, current: float, limit: float) -> str:
        if limit <= 0:
            return "critical"
        
        ratio = current / limit
        if ratio >= 1.2:
            return "critical"
        elif ratio >= 1.1:
            return "high"
        elif ratio >= 1.05:
            return "medium"
        else:
            return "low"
    
    def get_headroom(self, usage: ResourceUsage) -> Dict[str, float]:
        return {
            "cpu": self._limits.max_cpu_percent - usage.cpu_percent,
            "memory": self._limits.max_memory_percent - usage.memory_percent,
            "disk": self._limits.max_disk_percent - usage.disk_percent,
            "workers": self._limits.max_workers - usage.active_workers,
            "pending": self._limits.max_pending_tasks - usage.pending_tasks,
        }
    
    def get_utilization_ratio(self, usage: ResourceUsage) -> Dict[str, float]:
        def safe_ratio(current: float, limit: float) -> float:
            if limit <= 0:
                return float('inf') if current > 0 else 0.0
            return current / limit
        
        return {
            "cpu": safe_ratio(usage.cpu_percent, self._limits.max_cpu_percent),
            "memory": safe_ratio(usage.memory_percent, self._limits.max_memory_percent),
            "disk": safe_ratio(usage.disk_percent, self._limits.max_disk_percent),
            "workers": safe_ratio(usage.active_workers, self._limits.max_workers),
            "pending": safe_ratio(usage.pending_tasks, self._limits.max_pending_tasks),
        }
    
    def get_max_utilization(self, usage: ResourceUsage) -> Tuple[str, float]:
        ratios = self.get_utilization_ratio(usage)
        max_resource = max(ratios, key=ratios.get)
        return max_resource, ratios[max_resource]
    
    def can_accept_task(
        self, 
        usage: ResourceUsage,
        task_weight: float = 1.0,
        cpu_estimate: float = 5.0,
        memory_estimate_mb: float = 50.0,
    ) -> Tuple[bool, Optional[str]]:
        if usage.active_workers >= self._limits.max_workers:
            return False, f"Max workers reached ({self._limits.max_workers})"
        
        if usage.pending_tasks >= self._limits.max_pending_tasks:
            return False, f"Max pending tasks reached ({self._limits.max_pending_tasks})"
        
        estimated_cpu = usage.cpu_percent + (cpu_estimate * task_weight)
        if estimated_cpu > self._limits.max_cpu_percent * 1.1:
            return False, f"Estimated CPU too high ({estimated_cpu:.1f}%)"
        
        estimated_memory_mb = usage.memory_used_mb + (memory_estimate_mb * task_weight)
        if self._limits.max_memory_mb and estimated_memory_mb > self._limits.max_memory_mb:
            return False, f"Estimated memory too high ({estimated_memory_mb:.0f}MB)"
        
        if usage.memory_available_mb > 0:
            total_mb = usage.memory_used_mb + usage.memory_available_mb
            estimated_percent = (estimated_memory_mb / total_mb) * 100
            if estimated_percent > self._limits.max_memory_percent * 1.1:
                return False, f"Estimated memory percent too high ({estimated_percent:.1f}%)"
        
        return True, None
    
    def update_limits(self, **kwargs) -> None:
        for key, value in kwargs.items():
            if hasattr(self._limits, key):
                setattr(self._limits, key, value)
                logger.debug(f"Updated limit: {key}={value}")
            else:
                logger.warning(f"Unknown limit field: {key}")
