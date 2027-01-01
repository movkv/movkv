"""Write one JUnit case per suite, including the first failed check."""
import contextlib
import io
import time
import traceback
import xml.etree.ElementTree as ET


def run(arch, suites, output=None):
    results = ET.Element("testsuite", name=f"linux/{arch}", failures="0")
    start = time.monotonic()
    for name, check in suites.items():
        print(f"linux/{arch}: {name}")
        case = ET.SubElement(results, "testcase", classname=f"movkv.{arch}", name=name)
        before = time.monotonic()
        log = io.StringIO()
        try:
            with contextlib.redirect_stdout(log):
                check(arch)
                print(f"linux/{arch}: {name} OK")
        except Exception as error:
            results.set("failures", "1")
            failure = ET.SubElement(case, "failure", type=type(error).__name__, message=str(error))
            failure.text = traceback.format_exc()
            raise
        finally:
            print(log.getvalue(), end="")
            case.set("time", f"{time.monotonic() - before:.3f}")
            ET.SubElement(case, "system-out").text = log.getvalue()
            if output:
                results.set("tests", str(len(results)))
                results.set("time", f"{time.monotonic() - start:.3f}")
                ET.ElementTree(results).write(output.with_suffix(".xml"), encoding="utf-8")
                output.with_suffix(".log").write_text("".join(results.itertext()))
