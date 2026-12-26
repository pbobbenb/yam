"""Compatibility checks for configuration section names."""

import pathlib
import subprocess
import tempfile
import unittest


ROOT = pathlib.Path(__file__).resolve().parents[1]


class ConfigSectionsTest(unittest.TestCase):
    def test_section_names_and_legacy_settings(self):
        source = (ROOT / "src/Config.c").read_text()
        self.assertIn('fprintf(fh, "\\n[Email servers]\\n")', source)
        self.assertIn('fprintf(fh, "\\n[Miscellaneous]\\n")', source)
        self.assertNotIn('fprintf(fh, "\\n[First steps]\\n")', source)
        self.assertNotIn('fprintf(fh, "\\n[TCP/IP]\\n")', source)
        start = source.index('fprintf(fh, "\\n[Miscellaneous]\\n")')
        end = source.index('fprintf(fh, "\\n[Look&Feel]\\n")', start)
        section = source[start:end]
        self.assertEqual(source.count('fprintf(fh, "Location '), 1)
        self.assertEqual(source.count('fprintf(fh, "LocalCharset '), 1)
        location = next(line for line in section.splitlines() if '"Location ' in line)
        charset = next(line for line in section.splitlines() if '"LocalCharset ' in line)
        parse_location = next(line for line in source.splitlines() if 'stricmp(buf, "Location")' in line)
        parse_charset = next(line for line in source.splitlines() if 'stricmp(buf, "LocalCharset")' in line)
        program = r'''
#include <assert.h>
#include <ctype.h>
#include <stdio.h>
#include <string.h>
#include <strings.h>
#define stricmp strcasecmp
struct Config { char Location[80], DefaultLocalCodeset[80]; };
static size_t strlcpy(char *dst, const char *src, size_t size) {
  size_t len = strlen(src), n = len < size - 1 ? len : size - 1;
  memcpy(dst, src, n); dst[n] = 0; return len;
}
static void parse(struct Config *co, char *line) {
  char *buf = line, *value = strchr(buf, '='), *p;
  if(value != NULL) { value++; while(isspace((unsigned char)*value)) value++; }
  if((p = strchr(buf, '\n')) != NULL) *p = 0;
  for(p = buf; *p != 0 && *p != '=' && !isspace((unsigned char)*p); p++) {}
  *p = 0;
  if(buf[0] != 0 && value != NULL) {
    if(0) {}
''' + parse_location + "\n" + parse_charset + r'''
  }
}
static void write_settings(struct Config *co, FILE *fh) {
  fprintf(fh, "[Miscellaneous]\n");
''' + location + "\n" + charset + r'''
}
int main(void) {
  struct Config old = {{0}, {0}}, restored = {{0}, {0}};
  char header[] = "[First steps]\n", first[] = "Location = Europe/Stockholm\n";
  char second[] = "LocalCharset = ISO-8859-1\n", line[160];
  FILE *fh = tmpfile(); assert(fh);
  parse(&old, header); parse(&old, first); parse(&old, second);
  assert(!strcmp(old.Location, "Europe/Stockholm"));
  assert(!strcmp(old.DefaultLocalCodeset, "ISO-8859-1"));
  write_settings(&old, fh); rewind(fh);
  while(fgets(line, sizeof(line), fh)) parse(&restored, line);
  assert(!strcmp(restored.Location, old.Location));
  assert(!strcmp(restored.DefaultLocalCodeset, old.DefaultLocalCodeset));
  fclose(fh);
  return 0;
}
'''
        with tempfile.TemporaryDirectory() as tmp:
            path = pathlib.Path(tmp) / "sections.c"
            executable = pathlib.Path(tmp) / "sections"
            path.write_text(program)
            subprocess.run(["cc", "-std=c99", "-Wall", "-Wextra", "-Werror",
                            str(path), "-o", str(executable)], check=True)
            subprocess.run([str(executable)], check=True)


if __name__ == "__main__":
    unittest.main()
