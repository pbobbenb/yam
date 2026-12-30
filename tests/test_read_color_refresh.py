from pathlib import Path
import subprocess
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[1]


def extract(source, start, end):
    begin = source.index(start)
    return source[begin:source.index(end, begin)]


class ReadColorRefreshTest(unittest.TestCase):
    def test_new_colors_are_applied_without_reopening_the_object(self):
        source = (ROOT / "src/mui/MailTextEdit.c").read_text()
        helpers = extract(source, "/// ObtainPens()", "/// InsertAddressTreeNode()")
        method = extract(source, "// re-obtain the pens", "/// DECLARE(LoadFromFile)")
        method = method.replace("DECLARE(UpdateColors)", "static IPTR UpdateColors(Object *obj, struct Data *data)")
        method = method.replace("GETDATA;", "")

        program = r"""
#include <assert.h>
#include <stddef.h>
typedef long LONG; typedef long IPTR; typedef int Object;
#define TRUE 1
#define ENTER()
#define LEAVE()
#define RETURN(x)
#define ARRAY_SIZE(a) (sizeof(a)/sizeof((a)[0]))
#define muiRenderInfo(o) (o)
#define MUIPEN(p) (p)
static int held;
#define MUI_ObtainPen(mri, spec, flags) (held++, (LONG)*(spec))
#define MUI_ReleasePen(mri, pen) (held--)
#define set(obj, attr, value)
struct Config { int ColoredText, Color1stLevel, Color2ndLevel, Color3rdLevel,
                    Color4thLevel, ColorURL, ColorSignature; };
static struct Config config, *C = &config;
struct Data { LONG pens[7]; LONG colorMap[16]; int eventHandlerAdded; };
""" + helpers + method + r"""
int main(void)
{
  Object obj = 0;
  struct Data data = {0};

  config.Color1stLevel = 1;
  UpdateColors(&obj, &data);
  assert(held == 0);

  ObtainPens(&obj, &data);
  data.eventHandlerAdded = TRUE;
  config.Color1stLevel = 2;
  UpdateColors(&obj, &data);
  assert(data.colorMap[7] == 2);
  assert(held == 7);
  return 0;
}
"""
        with tempfile.TemporaryDirectory() as directory:
            source_file = Path(directory) / "test.c"
            source_file.write_text(program)
            binary = Path(directory) / "test"
            subprocess.run(["cc", str(source_file), "-o", str(binary)], check=True)
            subprocess.run([str(binary)], check=True)


if __name__ == "__main__":
    unittest.main()
