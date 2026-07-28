Course Learning OS (CLOS)

Vision

Build a fully local, automated learning system that:

1. Navigates purchased course content.
2. Lets the user choose:
   - Course
   - Learning Path
   - Starting Lecture
3. Automatically processes lectures sequentially.
4. Records lecture audio via existing tab-capture pipeline.
5. Transcribes locally using Whisper.
6. Generates structured HTML notes.
7. Tracks progress.
8. Supports pause/resume.
9. Can run unattended for hours.

This system is NOT a DRM bypass tool.

It only automates the same actions a human user performs:

- Open lecture
- Play lecture
- Set playback speed
- Record playing audio
- Transcribe locally
- Generate notes

---

Existing Components

Already built:

Recorder Service

Supports:

- Chrome Tab Audio
- WebM/Opus output
- Start recording
- Stop recording

REST API:

POST /record/start
POST /record/stop

Output:

recordings/
    lecture.webm

---

Transcription Service

Mac:

whisper.cpp
large-v3-turbo
Metal GPU

Windows:

faster-whisper
medium
CPU int8

Output:

transcript.txt
transcript.srt
notes.md

---

Notes Generator

Input:

transcript.txt

Output:

notes.html

Uses existing Claude Code skill.

---

New System Requirements

Component 1

Course Catalog Service

Purpose:

Discover and cache all courses and lectures.

Data Model:

interface Course {
  id: string;
  title: string;
  paths: LearningPath[];
}

interface LearningPath {
  id: string;
  title: string;
  lectures: Lecture[];
}

interface Lecture {
  id: string;
  title: string;
  url: string;
  duration?: number;
}

Storage:

data/catalog.json

---

Component 2

CLI Menu

When launched:

course-os

Display:

Select Course

1. Course A
2. Course B

After selection:

Select Path

1. AI/ML
2. DSA
3. Web3
4. DevOps

After selection:

Select Starting Lecture

---

Component 3

Progress Database

Use SQLite.

Schema:

courses
paths
lectures

progress

Track:

Not Started
Recording
Transcribing
Generating Notes
Completed
Failed

---

Component 4

Lecture Scheduler

Purpose:

Manage queue.

Example:

Current Queue

1. Ethereum Basics
2. Solana Intro
3. Solana Programs
4. Anchor Framework

Operations:

Start
Pause
Resume
Skip
Retry

---

Component 5

Browser Automation

Use Playwright.

Requirements:

1. Login support.
2. Persist browser session.
3. Open lecture URL.
4. Detect video element.
5. Set playback speed.

Example:

video.playbackRate = 1.5

6. Start playback.
7. Detect lecture completion.

Detection:

video.ended

Fallback:

currentTime
duration

---

Component 6

Recording Worker

When lecture starts:

Open Lecture
↓
Set 1.5x
↓
Start Recorder
↓
Play

When lecture ends:

Stop Recorder
↓
Save Recording

---

Component 7

Transcription Queue

Separate queue.

Workflow:

recording.webm
↓
transcription queue
↓
whisper
↓
transcript.txt
↓
transcript.srt

Config:

model: large-v3-turbo

Prefer Mac.

---

Component 8

Notes Queue

Workflow:

transcript.txt
↓
Claude Skill
↓
notes.html

Output:

notes/
    course/
        path/
            lecture/

---

Component 9

Directory Structure

storage/

courses/
recordings/
transcripts/
notes/
db/

logs/

Example:

notes/

web3/
    01-introduction.html

    02-ethereum.html

    03-solana.html

---

Component 10

Dashboard

Terminal UI.

Display:

Current Lecture:
Ethereum Basics

Progress:
████████░░ 80%

Status:
Recording

Remaining:
12m

---

Component 11

Resume Support

If process crashes:

course-os resume

Should continue from last incomplete lecture.

---

Component 12

Parallel Pipeline

IMPORTANT

Do NOT wait for transcription.

Desired flow:

Lecture 1 Recording
↓
Recording Ends

Lecture 2 Recording Starts

Meanwhile

Lecture 1 Transcription Starts

Pipeline:

Record
↓
Queue
↓
Transcribe
↓
Queue
↓
Generate Notes

Independent workers.

---

Configuration

config.yaml

playback_speed: 1.5

recording_workers: 1

transcription_workers: 1

notes_workers: 1

auto_resume: true

preferred_machine: mac

---

Future Features

Not required for MVP.

Learning Dashboard

Web3
██████░░░░ 60%

DSA
███░░░░░░░ 30%

---

Search

Search concept:
Kafka

Search across all notes.

---

Flashcards

Generate:

anki.apkg

from transcripts.

---

Concept Graph

Visualize:

Redis
 ↓
PubSub
 ↓
Kafka
 ↓
Streams

across lectures.

---

Tech Stack

Frontend:

Ink (CLI)
or
React

Backend:

Node.js
TypeScript

Browser Automation:

Playwright

Queue:

BullMQ

Database:

SQLite

Transcription:

Existing Whisper Service

Notes:

Existing Claude Skill

---

MVP Success Criteria

User runs:

course-os

Selects:

Course
Path
Starting Lecture

System then:

1. Opens lecture.
2. Sets playback speed to 1.5x.
3. Starts recording.
4. Detects lecture completion.
5. Stops recording.
6. Starts transcription.
7. Starts notes generation.
8. Opens next lecture.
9. Tracks progress.
10. Can resume after crash.

No manual intervention required after initial selection.# Course Learning OS (CLOS)

## Vision
Build a fully local, automated learning system that:
1. Navigates purchased course content.
2. Lets the user choose:
   - Course
   - Learning Path
   - Starting Lecture
3. Automatically processes lectures sequentially.
4. Records lecture audio via existing tab-capture pipeline.
5. Transcribes locally using Whisper.
6. Generates structured HTML notes.
7. Tracks progress.
8. Supports pause/resume.
9. Can run unattended for hours.

This system is **NOT** a DRM bypass tool.
It only automates the same actions a human user performs:
- Open lecture
- Play lecture
- Set playback speed
- Record playing audio
- Transcribe locally
- Generate notes

---

## Existing Components

### Recorder Service
Supports:
- Chrome Tab Audio
- WebM/Opus output
- Start recording
- Stop recording

**REST API:**
- `POST /record/start`
- `POST /record/stop`

**Output:**
`recordings/lecture.webm`

---

### Transcription Service
**Mac:**
- `whisper.cpp`
- `large-v3-turbo`
- Metal GPU

**Windows:**
- `faster-whisper`
- `medium`
- CPU int8

**Output:**
- `transcript.txt`
- `transcript.srt`
- `notes.md`

---

### Notes Generator
**Input:** `transcript.txt`
**Output:** `notes.html`
*Uses existing Claude Code skill.*

---

## New System Requirements

### Component 1: Course Catalog Service
**Purpose:** Discover and cache all courses and lectures.

**Data Model:**
```typescript
interface Course {
  id: string;
  title: string;
  paths: LearningPath[];
}
interface LearningPath {
  id: string;
  title: string;
  lectures: Lecture[];
}
interface Lecture {
  id: string;
  title: string;
  url: string;
  duration?: number;
}
Storage: data/catalog.json-----Component 2: CLI Menu

When launched: course-os

Display:
Select Course
Course A
Course B
After selection:
Select Path
AI/ML
DSA
Web3
DevOps
After selection:
Select Starting Lecture-----Component 3: Progress Database

Use SQLite.

Schema:
courses
paths
lectures
progress
Track:
Not Started
Recording
Transcribing
Generating Notes
Completed
Failed
-----Component 4: Lecture Scheduler

Purpose: Manage queue.

Example:
Current Queue
Ethereum Basics
Solana Intro
Solana Programs
Anchor Framework
Operations:
Start
Pause
Resume
Skip
Retry
-----Component 5: Browser Automation

Use Playwright.

Requirements:
Login support.
Persist browser session.
Open lecture URL.
Detect video element.
Set playback speed.
Example: video.playbackRate = 1.5
Start playback.
Detect lecture completion.
Detection: video.ended
Fallback: currentTime >= duration-----Component 6: Recording Worker

When lecture starts:
Open Lecture -> Set 1.5x -> Start Recorder -> Play

When lecture ends:
Stop Recorder -> Save Recording-----Component 7: Transcription Queue

Separate queue.

Workflow:
recording.webm -> transcription queue -> whisper -> transcript.txt / transcript.srt

Config:
model: large-v3-turbo
Prefer Mac.
-----Component 8: Notes Queue

Workflow:
transcript.txt -> Claude Skill -> notes.html

Output: notes/course/path/lecture/-----Component 9: Directory Structure

storage/
courses/
recordings/
transcripts/
notes/
db/
logs/
Example:
notes/web3/
01-introduction.html
02-ethereum.html
03-solana.html
-----Component 10: Dashboard

Terminal UI.

Display:
Current Lecture: Ethereum Basics
Progress: ████████░░ 80%
Status: Recording
Remaining: 12m
-----Component 11: Resume Support

If process crashes: course-os resume
Should continue from last incomplete lecture.-----Component 12: Parallel Pipeline

IMPORTANT: Do NOT wait for transcription.

Desired flow:
Lecture 1 Recording -> Recording Ends -> Lecture 2 Recording Starts
Meanwhile: Lecture 1 Transcription Starts

Pipeline:
Record -> Queue -> Transcribe -> Queue -> Generate Notes
Independent workers.-----Configuration

config.yaml
playback_speed: 1.5
recording_workers: 1
transcription_workers: 1
notes_workers: 1
auto_resume: true
preferred_machine: mac
-----Future Features

Not required for MVP.

Learning Dashboard:
Web3 ██████░░░░ 60%
DSA ███░░░░░░░ 30%

Search: Search concept (e.g., Kafka) across all notes.

Flashcards: Generate anki.apkg from transcripts.

Concept Graph: Visualize Redis -> PubSub -> Kafka -> Streams across lectures.-----Tech Stack
Frontend: Ink (CLI) or React
Backend: Node.js, TypeScript
Browser Automation: Playwright
Queue: BullMQ
Database: SQLite
Transcription: Existing Whisper Service
Notes: Existing Claude Skill
-----MVP Success Criteria

User runs: course-os
Selects: Course, Path, Starting Lecture

System then:
Opens lecture.
Sets playback speed to 1.5x.
Starts recording.
Detects lecture completion.
Stops recording.
Starts transcription.
Starts notes generation.
Opens next lecture.
Tracks progress.
Can resume after crash.
No manual intervention required after initial selection.-----Production RequirementsObservability Dashboard

The system must provide a real-time dashboard.
┌─────────────────────────────────────┐
│ Course Learning OS                  │
├─────────────────────────────────────┤
│ Current Course: Web3                │
│ Current Path: Solana                │
│ Current Lecture: Anchor Basics      │
├─────────────────────────────────────┤
│ Recording Progress                  │
│ ████████░░░░░░░░ 45%               │
│ 36m / 80m                           │
├─────────────────────────────────────┤
│ Transcription Progress              │
│ ████████████░░░░ 72%               │
├─────────────────────────────────────┤
│ Notes Generation                    │
│ ████████████████ 100%              │
├─────────────────────────────────────┤
│ Queue                               │
│ Remaining Lectures: 14              │
│ Completed Lectures: 27              │
│ Failed Lectures: 1                  │
├─────────────────────────────────────┤
│ ETA                                 │
│ Remaining Time: 8h 22m              │
└─────────────────────────────────────┘
-----Global Progress Tracking

Track:
interface LectureStatus {
  id: string;
  status:
    | "pending"
    | "recording"
    | "recorded"
    | "transcribing"
    | "transcribed"
    | "generating_notes"
    | "completed"
    | "failed";
  recordingPercent: number;
  transcriptionPercent: number;
  notesPercent: number;
  startedAt?: Date;
  completedAt?: Date;
  error?: string;
}
-----Error Recovery

The system must NEVER crash. Failures become jobs.
Example: Recording Failed -> Mark Job Failed -> Retry Later (NOT: Entire Application Crashes)Error Categories

Browser Errors:
Chrome closed, User logged out, Page refresh, Course site unavailable
Recovery: Reopen browser, Restore session, Resume lecture
Authentication Errors:
Session expired, Cookie expired
Recovery: Pause Queue, Prompt User Login, Continue
Store session state using Playwright persistent contexts so the user doesn't need to log in repeatedly.
Recording Errors:
Audio device unavailable, getDisplayMedia denied, No audio stream, Recorder crashed
Recovery: Retry 3 times. If still failing: Move lecture to failed queue, Continue.
Transcription Errors:
Whisper crashed, Out of memory, Corrupted recording
Recovery: Retry, Fallback model, Move to failed queue.
Notes Errors:
Claude timeout, Malformed transcript, HTML generation failure
Recovery: Retry, Save transcript anyway. Never lose transcript.
-----Resume Support

If machine reboots: course-os resume
Must restore: active queue, current lecture, progress, remaining lectures from SQLite.-----Metrics Collection

Store:
interface Metrics {
  lectureDuration: number;
  recordingDuration: number;
  transcriptionDuration: number;
  noteGenerationDuration: number;
  totalPipelineDuration: number;
}
-----Performance Dashboard

Display:
Average Recording Speed: 1.50x
Average Transcription Time: 14m
Average Notes Time: 2m
Average Total: 16m
-----ETA Prediction

Calculate:
Current Queue: 12 lectures
Estimated Remaining: 6h 43m-----Failure Dashboard

Display:
Failed Jobs
Solana Intro (Reason: Recording Error)
Kafka Basics (Reason: Whisper Timeout)
Allow: Retry, Skip, Delete-----Logging

Every action must be logged in logs/2026-06-22.log.
Example:
[INFO] Started Recording
[INFO] Recording Completed
[INFO] Started Transcription
[ERROR] Whisper Timeout
[INFO] Retry Attempt 1-----Notifications

Optional
Desktop notifications: Lecture Completed, Transcript Ready, Notes Ready, Queue Finished.-----Safety Requirements

Never delete recordings, transcripts, or notes until downstream processing succeeds.
Example: Recording -> Transcription -> Success -> Delete Recording (NOT: Recording -> Delete Recording -> Transcription Fails)-----Queue States
Pending
Recording
Recorded
Transcribing
Transcribed
Generating Notes
Completed
Failed
Skipped
All states visible in UI.
-----Admin Commands
course-os pause
course-os resume
course-os retry-failed
course-os skip-current
course-os dashboard
course-os queue
-----Production Goal

System should run: 20+ lectures, 10+ hours overnight without human intervention.
If a single lecture fails: Continue Queue. Do NOT stop the entire pipeline.













Production Requirements

Observability Dashboard

The system must provide a real-time dashboard.

Display:

┌─────────────────────────────────────┐
│ Course Learning OS                  │
├─────────────────────────────────────┤
│ Current Course: Web3                │
│ Current Path: Solana                │
│ Current Lecture: Anchor Basics      │
├─────────────────────────────────────┤
│ Recording Progress                  │
│ ████████░░░░░░░░ 45%               │
│ 36m / 80m                           │
├─────────────────────────────────────┤
│ Transcription Progress              │
│ ████████████░░░░ 72%               │
├─────────────────────────────────────┤
│ Notes Generation                    │
│ ████████████████ 100%              │
├─────────────────────────────────────┤
│ Queue                               │
│ Remaining Lectures: 14              │
│ Completed Lectures: 27              │
│ Failed Lectures: 1                  │
├─────────────────────────────────────┤
│ ETA                                 │
│ Remaining Time: 8h 22m              │
└─────────────────────────────────────┘

---

Global Progress Tracking

Track:

interface LectureStatus {
  id: string;

  status:
    | "pending"
    | "recording"
    | "recorded"
    | "transcribing"
    | "transcribed"
    | "generating_notes"
    | "completed"
    | "failed";

  recordingPercent: number;
  transcriptionPercent: number;
  notesPercent: number;

  startedAt?: Date;
  completedAt?: Date;

  error?: string;
}

---

Error Recovery

The system must NEVER crash.

Failures become jobs.

Example:

Recording Failed
↓
Mark Job Failed
↓
Retry Later

NOT:

Recording Failed
↓
Entire Application Crashes

---

Error Categories

Browser Errors

Examples:

Chrome closed
User logged out
Page refresh
Course site unavailable

Recovery:

Reopen browser
Restore session
Resume lecture

---

Authentication Errors

Examples:

Session expired
Cookie expired

Recovery:

Pause Queue
Prompt User Login
Continue

Store session state using Playwright persistent contexts so the user doesn't need to log in repeatedly.

---

Recording Errors

Examples:

Audio device unavailable
getDisplayMedia denied
No audio stream
Recorder crashed

Recovery:

Retry 3 times

If still failing:
Move lecture to failed queue
Continue processing remaining lectures

---

Transcription Errors

Examples:

Whisper crashed
Out of memory
Corrupted recording

Recovery:

Retry

Fallback model

Move to failed queue

---

Notes Errors

Examples:

Claude timeout
Malformed transcript
HTML generation failure

Recovery:

Retry

Save transcript anyway

Never lose transcript.

---

Resume Support

If machine reboots:

course-os resume

must restore:

- active queue
- current lecture
- progress
- remaining lectures

from SQLite.

---

Metrics Collection

Store:

interface Metrics {
  lectureDuration: number;

  recordingDuration: number;

  transcriptionDuration: number;

  noteGenerationDuration: number;

  totalPipelineDuration: number;
}

---

Performance Dashboard

Display:

Average Recording Speed

1.50x

Average Transcription Time

14m

Average Notes Time

2m

Average Total

16m

---

ETA Prediction

Calculate:

Current Queue

12 lectures

Estimated Remaining

6h 43m

---

Failure Dashboard

Display:

Failed Jobs

1. Solana Intro
Reason:
Recording Error

2. Kafka Basics
Reason:
Whisper Timeout

Allow:

Retry
Skip
Delete

---

Logging

Every action must be logged.

logs/

2026-06-22.log

Example:

[INFO]
Started Recording

[INFO]
Recording Completed

[INFO]
Started Transcription

[ERROR]
Whisper Timeout

[INFO]
Retry Attempt 1

---

Notifications

Optional

Desktop notifications:

Lecture Completed

Transcript Ready

Notes Ready

Queue Finished

---

Safety Requirements

Never delete:

- recordings
- transcripts
- notes

until downstream processing succeeds.

Example:

Recording
↓
Transcription
↓
Success
↓
Delete Recording

NOT:

Recording
↓
Delete Recording
↓
Transcription Fails

---

Queue States

Pending

Recording

Recorded

Transcribing

Transcribed

Generating Notes

Completed

Failed

Skipped

All states visible in UI.

---

Admin Commands

course-os pause

course-os resume

course-os retry-failed

course-os skip-current

course-os dashboard

course-os queue

---

Production Goal

System should run:

20+ lectures
10+ hours
overnight

without human intervention.

If a single lecture fails:

Continue Queue

Do NOT stop the entire pipeline.