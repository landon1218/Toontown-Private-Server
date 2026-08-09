from direct.directnotify import DirectNotifyGlobal
from direct.task import Task

import json
import os
import time

from toontown.toonbase import MultiplierEventGlobals


class MultiplierEventManagerAI:
    notify = DirectNotifyGlobal.directNotify.newCategory('MultiplierEventManagerAI')

    EventFile = os.path.join('config', 'multiplier_events.json')
    TaskName = 'multiplier-event-manager-task'

    def __init__(self, air):
        self.air = air
        self.events = {}
        self._lastActive = {}
        self._loaded = False
        self._loadEvents()

    def start(self):
        self._refreshActiveState(announce=False)
        taskMgr.remove(self.TaskName)
        taskMgr.doMethodLater(30.0, self.__eventTask, self.TaskName)

    def delete(self):
        taskMgr.remove(self.TaskName)

    def getJellybeanMultiplier(self):
        return self._getActiveMultiplier(MultiplierEventGlobals.EVENT_TYPE_JELLYBEAN)

    def getGagExperienceMultiplier(self):
        return self._getActiveMultiplier(MultiplierEventGlobals.EVENT_TYPE_GAG)

    def getActiveHolidayIds(self):
        ids = []
        for event in self.getActiveEvents().values():
            ids.extend(MultiplierEventGlobals.encodeHolidayIds(event['type'], event['multiplier']))
        return ids

    def getActiveEvents(self, now=None):
        if now is None:
            now = time.time()
        active = {}
        for eventType, event in list(self.events.items()):
            if event.get('start', 0) <= now < event.get('end', 0):
                active[eventType] = event.copy()
        return active

    def startEvent(self, eventType, multiplier, startTime, endTime, announce=True):
        eventType = MultiplierEventGlobals.normalizeEventType(eventType)
        if eventType is None:
            return 'Unknown multiplier event type. Use jellybean or gag.'
        multiplier = int(multiplier)
        if multiplier < 2:
            return 'Multiplier must be 2 or higher.'
        if endTime <= startTime:
            return 'End time must be after start time.'
        self.events[eventType] = {
            'type': eventType,
            'multiplier': multiplier,
            'start': float(startTime),
            'end': float(endTime),
            'created': time.time(),
        }
        self._saveEvents()
        self._refreshActiveState(announce=announce)
        return 'Scheduled %sx %s from %s to %s.' % (
            multiplier,
            MultiplierEventGlobals.getEventDisplayName(eventType),
            self._formatTime(startTime),
            self._formatTime(endTime))

    def stopEvent(self, eventType=None, announce=True):
        if eventType in (None, '', 'all'):
            if not self.events:
                return 'No multiplier events are scheduled.'
            removed = list(self.events.keys())
            self.events = {}
        else:
            eventType = MultiplierEventGlobals.normalizeEventType(eventType)
            if eventType not in self.events:
                return 'No scheduled multiplier event for that type.'
            removed = [eventType]
            del self.events[eventType]
        self._saveEvents()
        self._refreshActiveState(announce=announce, forcedEnded=removed)
        return 'Stopped %s.' % ', '.join([MultiplierEventGlobals.getEventDisplayName(x) for x in removed])

    def getStatusText(self):
        if not self.events:
            return 'No multiplier events are scheduled.'
        now = time.time()
        lines = []
        for eventType in MultiplierEventGlobals.EVENT_TYPES:
            event = self.events.get(eventType)
            if not event:
                continue
            if event.get('start', 0) <= now < event.get('end', 0):
                state = 'ACTIVE'
            elif now < event.get('start', 0):
                state = 'scheduled'
            else:
                state = 'expired'
            lines.append('%s: %sx, %s to %s (%s)' % (
                MultiplierEventGlobals.getEventDisplayName(eventType),
                int(event.get('multiplier', 1)),
                self._formatTime(event.get('start', 0)),
                self._formatTime(event.get('end', 0)),
                state))
        return ' | '.join(lines) if lines else 'No multiplier events are scheduled.'

    def _getActiveMultiplier(self, eventType):
        event = self.getActiveEvents().get(eventType)
        if not event:
            return 1
        return int(event.get('multiplier', 1))

    def _refreshActiveState(self, announce=True, forcedEnded=None):
        self._pruneExpiredEvents()
        active = self.getActiveEvents()
        oldActive = self._lastActive
        started = []
        ended = []
        for eventType, event in active.items():
            oldEvent = oldActive.get(eventType)
            if not oldEvent or int(oldEvent.get('multiplier', 1)) != int(event.get('multiplier', 1)):
                started.append(event)
        for eventType, event in oldActive.items():
            if eventType not in active:
                ended.append(eventType)
        if forcedEnded:
            for eventType in forcedEnded:
                if eventType not in ended:
                    ended.append(eventType)
        self._lastActive = dict((eventType, event.copy()) for eventType, event in active.items())
        self._updateNewsManager()
        if announce:
            for eventType in ended:
                self._broadcast(MultiplierEventGlobals.getEventEndedAnnouncement(eventType))
            for event in started:
                self._broadcast(MultiplierEventGlobals.getEventAnnouncement(event['type'], event['multiplier']))

    def _pruneExpiredEvents(self):
        now = time.time()
        removed = False
        for eventType, event in list(self.events.items()):
            if event.get('end', 0) <= now:
                del self.events[eventType]
                removed = True
        if removed:
            self._saveEvents()

    def _updateNewsManager(self):
        newsManager = getattr(self.air, 'newsManager', None)
        if newsManager:
            newsManager.updateHolidayIdList()

    def _broadcast(self, message):
        newsManager = getattr(self.air, 'newsManager', None)
        if newsManager:
            newsManager.sendSystemMessage(message, 0)

    def __eventTask(self, task):
        self._refreshActiveState(announce=True)
        return Task.again

    def _getFilePath(self):
        dataFolder = getattr(self.air, 'dataFolder', '') or ''
        return os.path.join(dataFolder, self.EventFile)

    def _loadEvents(self):
        self.events = {}
        path = self._getFilePath()
        if not os.path.exists(path):
            self._loaded = True
            return
        try:
            with open(path, 'r') as f:
                data = json.load(f)
        except Exception:
            self.notify.warning('Could not read multiplier event file: %s' % path)
            self._loaded = True
            return
        if isinstance(data, dict):
            rawEvents = data.get('events', data)
        else:
            rawEvents = {}
        for key, event in rawEvents.items():
            if not isinstance(event, dict):
                continue
            eventType = MultiplierEventGlobals.normalizeEventType(event.get('type', key))
            if eventType is None:
                continue
            try:
                multiplier = int(event.get('multiplier', 1))
                start = float(event.get('start', 0))
                end = float(event.get('end', 0))
            except Exception:
                continue
            if multiplier < 2 or end <= start:
                continue
            self.events[eventType] = {
                'type': eventType,
                'multiplier': multiplier,
                'start': start,
                'end': end,
                'created': float(event.get('created', start)),
            }
        self._loaded = True

    def _saveEvents(self):
        path = self._getFilePath()
        folder = os.path.dirname(path)
        if folder and not os.path.exists(folder):
            os.makedirs(folder)
        data = {'events': self.events}
        tmpPath = path + '.tmp'
        try:
            with open(tmpPath, 'w') as f:
                json.dump(data, f, indent=2, sort_keys=True)
            if os.path.exists(path):
                os.remove(path)
            os.rename(tmpPath, path)
        except Exception:
            self.notify.warning('Could not save multiplier event file: %s' % path)
            try:
                if os.path.exists(tmpPath):
                    os.remove(tmpPath)
            except Exception:
                pass

    def _formatTime(self, timestamp):
        try:
            return time.strftime('%Y-%m-%d %H:%M', time.localtime(float(timestamp)))
        except Exception:
            return str(timestamp)
