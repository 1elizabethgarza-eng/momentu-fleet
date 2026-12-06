-- Podcast answers from the "Drop your voice note here" thread (owner request 2026-12-06): a Discord voice message
-- (kind 'audio', stored like an uploaded note) or a text answer of up to 150 words (kind 'text', read by the host).
-- message_id = the member's thread message, so deleting it takes the answer back.
ALTER TABLE voice_note ADD COLUMN kind TEXT NOT NULL DEFAULT 'audio' CHECK (kind IN ('audio', 'text'));
ALTER TABLE voice_note ADD COLUMN text_body TEXT NOT NULL DEFAULT '';
ALTER TABLE voice_note ADD COLUMN message_id INTEGER;
CREATE INDEX voice_note_message ON voice_note (message_id);
