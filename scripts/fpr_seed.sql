-- Universal command registry: one row per command_type
DROP TABLE IF EXISTS universal_cmd;
CREATE TABLE universal_cmd (
  command_type TEXT PRIMARY KEY,
  command TEXT NOT NULL,
  vars JSONB DEFAULT '{}'::jsonb
);

-- Map PUID -> format key used by normalize_<format> command_type
DROP TABLE IF EXISTS fpr_format_map;
CREATE TABLE fpr_format_map (
  puid TEXT PRIMARY KEY,
  format TEXT NOT NULL
);

-- Sample commands (expects docker services running, workspace mounted at %WORKDIR%)
-- Identify/Verify (Siegfried, DROID)
INSERT INTO universal_cmd (command_type, command, vars) VALUES
  ('identify', 'docker run --rm --network none -v %WORKDIR%:/sip:ro,z aptrust/siegfried:latest sf -json %INPUT_CONT%', '{"placeholders":["WORKDIR","INPUT_CONT"]}'),
  ('verify',   'docker run --rm --hostname localhost --add-host localhost:127.0.0.1 --entrypoint java --network none -v %WORKDIR%:/sip:ro,z sip-droid:local -Dlog4j2.disableJmx=true -Dlog4j2.formatMsgNoLookups=true -Djava.net.preferIPv4Stack=true -jar /opt/droid/droid-command-line-6.9.10.jar -Nr %INPUT_CONT%', '{"placeholders":["WORKDIR","INPUT_CONT"]}'),
  -- Normalize commands (PDF -> TIFF via Ghostscript; TIFF passthrough)
  ('normalize_pdf',  'docker run --rm --network none --user 0:0 -v %WORKDIR%:/sip:Z sip-ghostscript:local -dBATCH -dNOPAUSE -sDEVICE=tiffgray -sOutputFile=%OUTPUT_CONT% %INPUT_CONT%', '{"placeholders":["WORKDIR","INPUT_CONT","OUTPUT_CONT"]}'),
  ('normalize_tiff', 'copy', '{"placeholders":["WORKDIR","INPUT_CONT","OUTPUT_CONT"]}');

-- PUID mapping (extend as needed)
INSERT INTO fpr_format_map (puid, format) VALUES
  ('fmt/18', 'pdf'),
  ('fmt/353', 'tiff');
