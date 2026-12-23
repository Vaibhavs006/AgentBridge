"""Every supported language: hand-counted complexity, I/O detection and the messy-text rule."""

import pytest

from agentbridge.analysis.codebase import parse_codebase
from agentbridge.analysis.complexity import ComplexityCalculator
from agentbridge.capability.heuristics import HeuristicDetector, is_test_file, text_task
from agentbridge.ingestion.file_scanner import FileScanner

# file -> (source, qualified name, complexity, I/O library)
CASES = {
    "m.py": ("import requests\ndef parse_email(text):\n    if text and len(text):\n        return requests.post('u', text)\n    return None\n",
             "parse_email", 3, "requests"),
    "m.js": ('import axios from "axios";\nexport function parseEmail(text) {\n  if (text && ok) { return axios.post("u", text); }\n  return null;\n}\n',
             "parseEmail", 3, "axios"),
    "m.ts": ('import axios from "axios";\nexport const parseEmail = async (text: string) => {\n  if (text) { return axios.post("u", text); }\n  return null;\n};\n',
             "parseEmail", 2, "axios"),
    "M.java": ("package a;\nimport java.net.URL;\nclass M {\n  String parseEmail(String text) {\n    if (text == null || bad) return null;\n    return new URL(text).getHost();\n  }\n}\n",
               "M.parseEmail", 3, "java.net"),
    "m.go": ('package m\nimport "net/http"\nfunc (s *Svc) ParseEmail(text string) error {\n\tif text == "" && s.ok {\n\t\treturn nil\n\t}\n\tswitch text {\n\tcase "a":\n\t\thttp.Get(text)\n\tdefault:\n\t}\n\treturn nil\n}\n',
             "Svc.ParseEmail", 4, "net/http"),
    "m.rb": ("class M\n  def parse_email(text)\n    return if text.empty? || !ok\n    HTTParty.post(text)\n  end\nend\n",
             "M.parse_email", 3, "HTTParty"),
    "m.php": ("<?php\nuse GuzzleHttp\\Client;\nclass M {\n  function parseEmail(string $text) {\n    if ($text && $ok) { return (new Client())->get($text); }\n    return $text ? 1 : 2;\n  }\n}\n",
              "M.parseEmail", 4, "GuzzleHttp"),
    "m.cs": ("class M {\n  async Task<string> ParseEmail(string text) {\n    if (text == null) return null;\n    foreach (var c in text) { }\n    return await new HttpClient().GetStringAsync(text);\n  }\n}\n",
             "M.ParseEmail", 3, "HttpClient"),
    "m.c": ("#include <curl/curl.h>\nint parse_email(const char *text) {\n  if (text && ok) {\n    curl_easy_perform(h);\n  }\n  return 0;\n}\n",
            "parse_email", 3, "curl_easy_perform"),
    "m.cpp": ("int Mail::parseEmail(std::string text) {\n  for (auto c : text) {\n    if (c) { curl_easy_perform(h); }\n  }\n  return 0;\n}\n",
              "Mail.parseEmail", 3, "curl_easy_perform"),
    "m.rs": ("impl Mail {\n    async fn parse_email(&self, text: &str) -> i32 {\n        if text.is_empty() || self.x {\n            return 1;\n        }\n        reqwest::get(text).await;\n        match text { \"a\" => 1, _ => 2 }\n    }\n}\n",
             "Mail.parse_email", 4, "reqwest"),
    "m.kt": ("package a\nimport java.net.URL\nclass M {\n  suspend fun parseEmail(text: String): Int {\n    if (text == \"\" && ok) { return 1 }\n    return URL(text).port\n  }\n}\n",
             "M.parseEmail", 3, "java.net"),
    "m.scala": ("package a\nimport java.net.URL\nobject M {\n  def parseEmail(text: String): Int = {\n    text match {\n      case \"a\" => 1\n      case _ => new URL(text).getPort\n    }\n  }\n}\n",
                "M.parseEmail", 2, "java.net"),
    "m.swift": ("class M {\n  func parseEmail(text: String) async -> Int {\n    guard ok else { return 2 }\n    if text.isEmpty && ok { return 1 }\n    URLSession.shared.dataTask(text)\n    return 0\n  }\n}\n",
                "M.parseEmail", 4, "URLSession"),
}


@pytest.mark.parametrize("name", CASES)
def test_language(tmp_path, name) -> None:
    source, qualname, complexity, library = CASES[name]
    (tmp_path / name).write_text(source)
    parsed = parse_codebase(FileScanner(tmp_path).scan())
    ComplexityCalculator().annotate(parsed[0])
    fn = next(f for f in parsed[0].info.functions if f.qualname == qualname)
    assert fn.complexity == complexity
    a = next(x for x in HeuristicDetector().detect([p.info for p in parsed]) if x.qualname == qualname)
    assert a.io_libraries == [library]
    assert "messy_text" in {s.kind for s in a.signals} and a.verdict == "candidate"


@pytest.mark.parametrize("name,signature,expected", [
    ("extractInvoiceLines", "extractInvoiceLines(raw)", ("extract", "invoice")),
    ("extract", "def extract(self, content: str)", ("extract", "content")),
    ("summarize_comments", "def summarize_comments(items)", ("summarize", "comment")),
    ("parse_args", "def parse_args(argv)", None),            # interprets something, but not human text
    ("send_email", "def send_email(message)", None),         # handles text, but does not interpret it
    ("context_manager", "def context_manager(x)", None),     # 'text' only inside another word
])
def test_text_task(name, signature, expected) -> None:
    assert text_task(name, signature) == expected


def test_test_files_in_other_languages() -> None:
    for path in ("a/order_test.go", "spec/order_spec.rb", "a/OrderTest.kt", "Shop.Tests/A.cs", "a/OrderTests.swift"):
        assert is_test_file(path), path
    assert not is_test_file("a/latest.go") and not is_test_file("a/Contest.java")


def test_php_library_does_not_count_itself_as_io(tmp_path) -> None:
    (tmp_path / "Pool.php").write_text(
        "<?php\nnamespace GuzzleHttp\\Sub;\nuse GuzzleHttp\\Client;\nuse Aws\\S3Client;\n"
        "class Pool {\n  function process($x) {\n    new Client();\n    return new S3Client($x);\n  }\n}\n")
    parsed = parse_codebase(FileScanner(tmp_path).scan())
    assert HeuristicDetector().detect([p.info for p in parsed])[0].io_libraries == ["Aws"]
