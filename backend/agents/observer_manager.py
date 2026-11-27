"""
Multi-User Observer Manager
Creates and manages observer instances for all active users
"""

import asyncio
import logging
from typing import Dict
from datetime import datetime

from core.database import get_db_session, UserConfiguration, User
from agents.user_observer import UserObserverAgent
from sqlalchemy import select

logger = logging.getLogger(__name__)


class MultiUserObserverManager:
    """
    Manages UserObserverAgent instances for all active users
    Dynamically creates/destroys observers based on user configurations
    """

    def __init__(self, planner):
        """
        Initialize manager

        Args:
            planner: Global planner instance (shared across users)
        """
        self.planner = planner
        self.observers: Dict[str, UserObserverAgent] = {}  # key: user_id:repo -> observer
        self.running = False
        self.sync_task = None
        self.sync_interval = 120  # Sync every 2 minutes

        logger.info("[OBSERVER-MANAGER] Initialized")

    async def start(self):
        """Start observer manager"""
        if self.running:
            logger.warning("[OBSERVER-MANAGER] Already running")
            return

        self.running = True

        logger.info("[OBSERVER-MANAGER] Starting...")

        # Initial sync
        await self._sync_observers()

        # Start periodic sync
        self.sync_task = asyncio.create_task(self._sync_loop())

        logger.info(f"[OBSERVER-MANAGER] Started with {len(self.observers)} active observers")

    async def stop(self):
        """Stop observer manager"""
        self.running = False

        # Cancel sync task
        if self.sync_task:
            self.sync_task.cancel()
            try:
                await self.sync_task
            except asyncio.CancelledError:
                pass

        # Stop all observers
        for key, observer in list(self.observers.items()):
            await observer.stop_monitoring()
            del self.observers[key]

        logger.info("[OBSERVER-MANAGER] Stopped")

    async def _sync_loop(self):
        """Periodically sync observers with database"""
        while self.running:
            try:
                await asyncio.sleep(self.sync_interval)
                await self._sync_observers()

            except asyncio.CancelledError:
                break
            except Exception as e:
                logger.error(f"[OBSERVER-MANAGER] Sync loop error: {e}", exc_info=True)
                await asyncio.sleep(60)

    async def _sync_observers(self):
        """Sync observers with active user configurations"""
        try:
            async with get_db_session() as session:
                # Get all enabled configurations with user data
                result = await session.execute(
                    select(UserConfiguration, User).join(
                        User, UserConfiguration.user_id == User.id
                    ).where(
                        UserConfiguration.enabled == True
                    )
                )

                active_configs = result.all()

                # Track active keys
                active_keys = set()

                # Create/update observers
                for config, user in active_configs:
                    key = f"{config.user_id}:{config.repository}"
                    active_keys.add(key)

                    # Create observer if doesn't exist
                    if key not in self.observers:
                        await self._create_observer(config, user)
                    else:
                        # Update existing observer's credentials if changed
                        observer = self.observers[key]
                        if observer.gemini_api_key != config.gemini_api_key:
                            observer.gemini_api_key = config.gemini_api_key
                            logger.info(f"[OBSERVER-MANAGER] Updated credentials for {user.username}/{config.repository}")

                # Remove observers for disabled/deleted configs
                to_remove = [k for k in self.observers.keys() if k not in active_keys]
                for key in to_remove:
                    await self._remove_observer(key)

                if to_remove:
                    logger.info(f"[OBSERVER-MANAGER] Removed {len(to_remove)} inactive observers")

        except Exception as e:
            logger.error(f"[OBSERVER-MANAGER] Sync error: {e}", exc_info=True)

    async def _create_observer(self, config: UserConfiguration, user: User):
        """Create and start observer for user's repository"""
        try:
            key = f"{config.user_id}:{config.repository}"

            # Create observer instance
            observer = UserObserverAgent(
                user_id=user.id,
                username=user.username,
                repository=config.repository,
                github_token=user.github_token,
                planner=self.planner,
                gemini_api_key=config.gemini_api_key
            )

            # Start monitoring
            await observer.start_monitoring()

            # Store observer
            self.observers[key] = observer

            logger.info(f"[OBSERVER-MANAGER] Created observer for {user.username}/{config.repository}")

        except Exception as e:
            logger.error(f"[OBSERVER-MANAGER] Failed to create observer for {config.repository}: {e}", exc_info=True)

    async def _remove_observer(self, key: str):
        """Stop and remove observer"""
        if key in self.observers:
            observer = self.observers[key]

            # Stop monitoring
            await observer.stop_monitoring()

            # Remove from dict
            del self.observers[key]

            logger.info(f"[OBSERVER-MANAGER] Removed observer: {key}")

    def get_active_observers(self) -> Dict[str, Dict]:
        """Get list of active observers"""
        return {
            key: {
                "user_id": observer.user_id,
                "username": observer.username,
                "repository": observer.repository,
                "monitoring": observer.monitoring,
                "processed_runs": len(observer.processed_runs)
            }
            for key, observer in self.observers.items()
        }

    async def get_observer_for_user(self, user_id: str, repository: str = None) -> UserObserverAgent:
        """Get observer instance for a specific user"""
        if repository:
            key = f"{user_id}:{repository}"
            return self.observers.get(key)
        else:
            # Return first observer for user
            for key, observer in self.observers.items():
                if observer.user_id == user_id:
                    return observer
            return None

    async def force_sync(self):
        """Force immediate sync (useful for testing or after config changes)"""
        logger.info("[OBSERVER-MANAGER] Force sync triggered")
        await self._sync_observers()

    async def health_check(self) -> Dict:
        """Health check for observer manager"""
        observers_health = {}

        for key, observer in self.observers.items():
            observers_health[key] = await observer.health_check()

        return {
            "running": self.running,
            "total_observers": len(self.observers),
            "active_observers": sum(1 for obs in self.observers.values() if obs.monitoring),
            "observers": observers_health
        }