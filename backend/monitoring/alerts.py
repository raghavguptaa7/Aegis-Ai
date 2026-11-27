"""
Alerting system for Aegis
Sends alerts when incidents are detected or healing fails
"""
import asyncio
import json
import logging
import smtplib
from datetime import datetime
from email.mime.text import MIMEText
from email.mime.multipart import MIMEMultipart
from typing import Dict, List, Any, Optional

import aiohttp

from core.config import settings
from core.tools import async_retry

logger = logging.getLogger(__name__)

class AlertManager:
    """
    Manages alerts for incidents and system events.

    Supports multiple channels:
    - Slack (optional)
    - Email (optional)
    - Webhook (optional)
    - Console/Logs (always enabled)

    For competition: Focus on console logs that judges can see.
    Slack/Email are bonus features if configured.
    """

    def __init__(self):
        # Alert channels configuration
        self.channels = {
            "console": True,  # Always enabled for demo
            "slack": False,
            "email": False,
            "webhook": False
        }

        # Initialize channels
        self._init_channels()

        # Alert templates
        self.templates = self._load_templates()

        # Alert history (for API endpoints)
        self.alert_history = []
        self.max_history = 100

        # Rate limiting to prevent alert spam
        self.last_alert_time = {}
        self.alert_cooldown = 60  # seconds (reduced for demo)

        logger.info(" Alert manager initialized")

    def _init_channels(self):
        """Initialize alert channels based on configuration"""

        # Slack integration (optional)
        slack_token = getattr(settings, 'SLACK_TOKEN', None)
        if slack_token:
            try:
                from slack_sdk import WebClient
                self.slack_client = WebClient(token=slack_token)
                self.slack_channel = getattr(settings, 'SLACK_CHANNEL', '#alerts')
                self.channels["slack"] = True
                logger.info(" Slack alerts enabled")
            except ImportError:
                logger.warning("slack_sdk not installed. Install with: pip install slack_sdk")
            except Exception as e:
                logger.warning(f"Failed to initialize Slack: {e}")

        # Email configuration (optional)
        smtp_server = getattr(settings, 'SMTP_SERVER', None)
        if smtp_server:
            self.smtp_config = {
                "server": smtp_server,
                "port": getattr(settings, 'SMTP_PORT', 587),
                "username": getattr(settings, 'SMTP_USERNAME', None),
                "password": getattr(settings, 'SMTP_PASSWORD', None),
                "from": getattr(settings, 'EMAIL_FROM', 'aegis@example.com'),
                "to": getattr(settings, 'EMAIL_TO', 'admin@example.com')
            }
            self.channels["email"] = True
            logger.info(" Email alerts enabled")

        # Webhook configuration (optional)
        webhook_url = getattr(settings, 'WEBHOOK_URL', None)
        if webhook_url:
            self.webhook_url = webhook_url
            self.channels["webhook"] = True
            logger.info(" Webhook alerts enabled")

        # Log enabled channels
        enabled = [ch for ch, enabled in self.channels.items() if enabled]
        logger.info(f"Alert channels enabled: {', '.join(enabled)}")

    def _load_templates(self) -> Dict[str, Any]:
        """Load alert templates for different alert types"""
        return {
            "incident_detected": {
                "console": "🚨 INCIDENT DETECTED | Type: {type} | Severity: {severity} | Service: {service} | Error: {error_message}",
                "slack": {
                    "color": "#FF0000",
                    "title": "🚨 Incident Detected",
                    "fields": [
                        {"title": "Type", "value": "{type}", "short": True},
                        {"title": "Severity", "value": "{severity}", "short": True},
                        {"title": "Service", "value": "{service}", "short": True},
                        {"title": "Incident ID", "value": "{incident_id}", "short": True},
                        {"title": "Error", "value": "{error_message}", "short": False}
                    ]
                },
                "email": {
                    "subject": "🚨 Aegis Alert: Incident Detected - {type}",
                    "body": """
                    <h2>🚨 Incident Detected</h2>
                    <p><strong>Type:</strong> {type}</p>
                    <p><strong>Severity:</strong> {severity}</p>
                    <p><strong>Service:</strong> {service}</p>
                    <p><strong>Error:</strong> {error_message}</p>
                    <p><strong>Time:</strong> {timestamp}</p>
                    <p><strong>Incident ID:</strong> {incident_id}</p>
                    <hr>
                    <p>Aegis is now working on fixing this issue automatically.</p>
                    <p><em>You will receive another alert when the issue is resolved.</em></p>
                    """
                }
            },
            "incident_resolved": {
                "console": "✅ INCIDENT RESOLVED | Type: {type} | Resolution: {resolution} | Duration: {duration} | Incident: {incident_id}",
                "slack": {
                    "color": "#00FF00",
                    "title": "✅ Incident Resolved",
                    "fields": [
                        {"title": "Type", "value": "{type}", "short": True},
                        {"title": "Resolution", "value": "{resolution}", "short": True},
                        {"title": "Duration", "value": "{duration}", "short": True},
                        {"title": "Incident ID", "value": "{incident_id}", "short": True},
                        {"title": "Root Cause", "value": "{root_cause}", "short": False}
                    ]
                },
                "email": {
                    "subject": "✅ Aegis: Incident Resolved - {type}",
                    "body": """
                    <h2>✅ Incident Resolved</h2>
                    <p><strong>Type:</strong> {type}</p>
                    <p><strong>Resolution:</strong> {resolution}</p>
                    <p><strong>Time Taken:</strong> {duration}</p>
                    <p><strong>Incident ID:</strong> {incident_id}</p>
                    <p><strong>Root Cause:</strong> {root_cause}</p>
                    <p><strong>Fix Applied:</strong> {fix_summary}</p>
                    <hr>
                    <p>The issue has been successfully resolved by Aegis autonomously.</p>
                    """
                }
            },
            "healing_failed": {
                "console": "⚠️  HEALING FAILED | Type: {type} | Reason: {reason} | Incident: {incident_id} | Action: Manual intervention required",
                "slack": {
                    "color": "#FFA500",
                    "title": "⚠️ Healing Failed",
                    "fields": [
                        {"title": "Incident Type", "value": "{type}", "short": True},
                        {"title": "Incident ID", "value": "{incident_id}", "short": True},
                        {"title": "Failure Reason", "value": "{reason}", "short": False},
                        {"title": "Action Required", "value": "⚠️ Manual intervention needed", "short": False}
                    ]
                },
                "email": {
                    "subject": "⚠️ Aegis: Healing Failed - Manual Action Required",
                    "body": """
                    <h2>⚠️ Healing Failed</h2>
                    <p><strong>Incident Type:</strong> {type}</p>
                    <p><strong>Reason:</strong> {reason}</p>
                    <p><strong>Incident ID:</strong> {incident_id}</p>
                    <p><strong>Time:</strong> {timestamp}</p>
                    <hr>
                    <p><strong>⚠️ Action Required:</strong> Manual intervention needed</p>
                    <p>Aegis attempted to fix the issue automatically but was unable to succeed.</p>
                    <p>Please investigate manually and take appropriate action.</p>
                    """
                }
            },
            "rollback_triggered": {
                "console": "↩️  ROLLBACK TRIGGERED | Type: {type} | Reason: {reason} | Incident: {incident_id} | Status: Rolling back deployment",
                "slack": {
                    "color": "#FF4500",
                    "title": "↩️ Rollback Triggered",
                    "fields": [
                        {"title": "Incident Type", "value": "{type}", "short": True},
                        {"title": "Incident ID", "value": "{incident_id}", "short": True},
                        {"title": "Rollback Reason", "value": "{reason}", "short": False},
                        {"title": "Status", "value": "⏮️ Rolling back to previous version", "short": False}
                    ]
                },
                "email": {
                    "subject": "↩️ Aegis: Rollback Triggered",
                    "body": """
                    <h2>↩️ Rollback Triggered</h2>
                    <p><strong>Incident Type:</strong> {type}</p>
                    <p><strong>Reason:</strong> {reason}</p>
                    <p><strong>Incident ID:</strong> {incident_id}</p>
                    <p><strong>Time:</strong> {timestamp}</p>
                    <hr>
                    <p>Aegis detected issues after deployment and is autonomously rolling back to the previous stable version.</p>
                    <p>You will receive another alert once the rollback is complete.</p>
                    """
                }
            },
            "deployment_success": {
                "console": "🚀 DEPLOYMENT SUCCESS | Incident: {incident_id} | Confidence: {confidence}% | Status: System stable",
                "slack": {
                    "color": "#00AA00",
                    "title": "🚀 Deployment Successful",
                    "fields": [
                        {"title": "Incident ID", "value": "{incident_id}", "short": True},
                        {"title": "Confidence Score", "value": "{confidence}%", "short": True},
                        {"title": "Status", "value": "✅ System stable", "short": False}
                    ]
                }
            },
            "ci_failure_detected": {
                "console": "🔴 CI FAILURE DETECTED | Commit: {commit_sha} | Branch: {branch} | Workflow: {workflow_name}",
                "slack": {
                    "color": "#DC143C",
                    "title": "🔴 CI Failure Detected",
                    "fields": [
                        {"title": "Commit", "value": "{commit_sha}", "short": True},
                        {"title": "Branch", "value": "{branch}", "short": True},
                        {"title": "Workflow", "value": "{workflow_name}", "short": True},
                        {"title": "Status", "value": "Aegis is analyzing...", "short": False}
                    ]
                }
            },
            "pr_created": {
                "console": "📝 PULL REQUEST CREATED | PR #{pr_number} | Title: {pr_title} | URL: {pr_url}",
                "slack": {
                    "color": "#4169E1",
                    "title": "📝 Pull Request Created",
                    "fields": [
                        {"title": "PR Number", "value": "#{pr_number}", "short": True},
                        {"title": "Title", "value": "{pr_title}", "short": False},
                        {"title": "URL", "value": "<{pr_url}|View PR>", "short": False}
                    ]
                }
            }
        }

    async def send_alert(self, alert_type: str, data: Dict[str, Any]):
        """
        Send alert through all configured channels.

        Args:
            alert_type: Type of alert (e.g., "incident_detected")
            data: Alert data (placeholders for templates)
        """
        # Check rate limiting (prevent spam)
        if not self._check_rate_limit(alert_type, data):
            return

        # Get template
        template = self.templates.get(alert_type)
        if not template:
            logger.warning(f"No template for alert type: {alert_type}")
            return

        # Format data with timestamp
        formatted_data = data.copy()
        formatted_data["timestamp"] = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

        # Send through each enabled channel
        tasks = []

        # Console logging (always enabled for demo)
        if self.channels["console"] and "console" in template:
            self._send_console_alert(template["console"], formatted_data)

        # Slack (if configured)
        if self.channels["slack"] and "slack" in template:
            tasks.append(self._send_slack_alert(template["slack"], formatted_data))

        # Email (if configured)
        if self.channels["email"] and "email" in template:
            tasks.append(self._send_email_alert(template["email"], formatted_data))

        # Webhook (if configured)
        if self.channels["webhook"]:
            tasks.append(self._send_webhook_alert(alert_type, formatted_data))

        # Execute all async alert tasks
        if tasks:
            results = await asyncio.gather(*tasks, return_exceptions=True)

            # Log failures
            for i, result in enumerate(results):
                if isinstance(result, Exception):
                    logger.error(f"Alert channel failed: {result}")

        # Record alert in history
        self._record_alert(alert_type, formatted_data)

    def _check_rate_limit(self, alert_type: str, data: Dict[str, Any]) -> bool:
        """Check if alert should be rate limited"""
        alert_key = f"{alert_type}_{data.get('incident_id', 'global')}"
        current_time = datetime.now().timestamp()

        if alert_key in self.last_alert_time:
            time_since_last = current_time - self.last_alert_time[alert_key]
            if time_since_last < self.alert_cooldown:
                logger.debug(f"Alert {alert_key} rate limited (sent {time_since_last:.0f}s ago)")
                return False

        # Update last alert time
        self.last_alert_time[alert_key] = current_time
        return True

    def _send_console_alert(self, template: str, data: Dict[str, Any]):
        """Send alert to console (always visible in logs)"""
        message = self._format_string(template, data)

        # Use appropriate log level based on alert type
        if "INCIDENT DETECTED" in message or "FAILED" in message:
            logger.warning(message)
        elif "RESOLVED" in message or "SUCCESS" in message:
            logger.info(message)
        else:
            logger.info(message)

    @async_retry(max_attempts=3, delay=2.0)
    async def _send_slack_alert(self, template: Dict[str, Any], data: Dict[str, Any]):
        """Send alert to Slack"""
        try:
            # Format fields
            fields = []
            for field_template in template.get("fields", []):
                field = {
                    "title": field_template.get("title", ""),
                    "value": self._format_string(field_template.get("value", ""), data),
                    "short": field_template.get("short", False)
                }
                fields.append(field)

            # Create attachment
            attachment = {
                "color": template.get("color", "#36a64f"),
                "title": self._format_string(template.get("title", "Alert"), data),
                "fields": fields,
                "footer": "Aegis.dev - Autonomous Healing Agent",
                "ts": int(datetime.now().timestamp())
            }

            # Send to Slack
            response = self.slack_client.chat_postMessage(
                channel=self.slack_channel,
                text=self._format_string(template.get("title", "Alert"), data),
                attachments=[attachment]
            )

            logger.debug(f"Slack alert sent: {response['ts']}")

        except Exception as e:
            logger.error(f"Slack alert failed: {e}")
            raise

    @async_retry(max_attempts=2, delay=2.0)
    async def _send_email_alert(self, template: Dict[str, Any], data: Dict[str, Any]):
        """Send alert via email"""
        try:
            # Format subject and body
            subject = self._format_string(template.get("subject", "Aegis Alert"), data)
            body = self._format_string(template.get("body", ""), data)

            # Create message
            msg = MIMEMultipart("alternative")
            msg["Subject"] = subject
            msg["From"] = self.smtp_config["from"]
            msg["To"] = self.smtp_config["to"]

            # Add HTML body
            html_part = MIMEText(body, "html")
            msg.attach(html_part)

            # Send email
            await asyncio.to_thread(self._send_email_sync, msg)

            logger.debug(f"Email alert sent to {self.smtp_config['to']}")

        except Exception as e:
            logger.error(f"Email alert failed: {e}")
            raise

    def _send_email_sync(self, msg: MIMEMultipart):
        """Synchronous email sending (run in thread)"""
        with smtplib.SMTP(self.smtp_config["server"], self.smtp_config["port"]) as server:
            server.starttls()
            if self.smtp_config["username"]:
                server.login(self.smtp_config["username"], self.smtp_config["password"])
            server.send_message(msg)

    @async_retry(max_attempts=3, delay=1.0)
    async def _send_webhook_alert(self, alert_type: str, data: Dict[str, Any]):
        """Send alert to webhook endpoint"""
        try:
            payload = {
                "alert_type": alert_type,
                "data": data,
                "timestamp": datetime.now().isoformat(),
                "source": "Aegis.dev"
            }

            async with aiohttp.ClientSession() as session:
                async with session.post(
                    self.webhook_url,
                    json=payload,
                    timeout=aiohttp.ClientTimeout(total=10)
                ) as response:
                    if response.status >= 400:
                        raise Exception(f"Webhook returned {response.status}")

            logger.debug(f"Webhook alert sent to {self.webhook_url}")

        except Exception as e:
            logger.error(f"Webhook alert failed: {e}")
            raise

    def _format_string(self, template: str, data: Dict[str, Any]) -> str:
        """Replace placeholders in template with data"""
        result = template
        for key, value in data.items():
            placeholder = f"{{{key}}}"
            result = result.replace(placeholder, str(value))
        return result

    def _record_alert(self, alert_type: str, data: Dict[str, Any]):
        """Record alert in history for API access"""
        alert_record = {
            "type": alert_type,
            "data": data,
            "timestamp": datetime.now().isoformat(),
            "channels": [ch for ch, enabled in self.channels.items() if enabled]
        }

        self.alert_history.append(alert_record)

        # Trim history
        if len(self.alert_history) > self.max_history:
            self.alert_history.pop(0)

    async def get_alert_history(self, limit: int = 10) -> List[Dict[str, Any]]:
        """Get recent alert history"""
        return self.alert_history[-limit:] if self.alert_history else []

    async def send_test_alert(self, channel: str = "all") -> Dict[str, Any]:
        """Send test alert to verify configuration"""
        test_data = {
            "type": "test_incident",
            "severity": "info",
            "service": "test_service",
            "error_message": "This is a test alert from Aegis",
            "incident_id": f"test_{int(datetime.now().timestamp())}",
            "duration": "0s",
            "resolution": "test_passed",
            "root_cause": "Manual test trigger",
            "fix_summary": "No fix needed - this is a test",
            "reason": "Testing alert system",
            "confidence": "100"
        }

        await self.send_alert("incident_detected", test_data)

        return {
            "status": "success",
            "message": "Test alert sent",
            "channels": [ch for ch, enabled in self.channels.items() if enabled],
            "data": test_data
        }

    def get_status(self) -> Dict[str, Any]:
        """Get alert manager status"""
        return {
            "enabled_channels": [ch for ch, enabled in self.channels.items() if enabled],
            "total_alerts_sent": len(self.alert_history),
            "rate_limit_cooldown": self.alert_cooldown
        }

    async def cleanup(self):
        """Cleanup resources"""
        logger.info(" Cleaning up alert manager")
        self.alert_history.clear()
        self.last_alert_time.clear()

# Global alert manager instance
alert_manager = AlertManager()