"""What counts as external I/O or text handling, per language.

Keys are import paths (longest prefix wins) or, for the languages in BY_NAME, the names that appear
in code, because their imports do not say which class or function came from where.
"""

PYTHON_IO: dict[str, str] = {
    # http and network
    "requests": "http", "httpx": "http", "aiohttp": "http", "urllib3": "http", "urllib.request": "http",
    "http.client": "http", "websockets": "http", "grpc": "http", "paramiko": "network", "ftplib": "network",
    "smtplib": "messaging", "imaplib": "messaging", "twilio": "messaging", "slack_sdk": "messaging", "sendgrid": "messaging",
    # databases, caches and queues
    "sqlalchemy": "database", "psycopg": "database", "psycopg2": "database", "asyncpg": "database",
    "pymysql": "database", "MySQLdb": "database", "mysql": "database", "sqlite3": "database", "pymongo": "database",
    "motor": "database", "peewee": "database", "elasticsearch": "database", "cassandra": "database",
    "redis": "cache", "pymemcache": "cache", "celery": "queue", "kafka": "queue", "confluent_kafka": "queue",
    "pika": "queue", "kombu": "queue",
    # cloud, payments and LLMs
    "boto3": "cloud", "botocore": "cloud", "azure": "cloud", "google": "cloud", "stripe": "payments",
    "openai": "llm", "anthropic": "llm", "litellm": "llm", "cohere": "llm", "langchain": "llm",
}
_JS_IO: dict[str, str] = {
    "fetch": "http", "axios": "http", "got": "http", "node-fetch": "http", "superagent": "http", "undici": "http",
    "http": "http", "https": "http", "ws": "http", "nodemailer": "messaging", "twilio": "messaging",
    "pg": "database", "mysql": "database", "mysql2": "database", "mongodb": "database", "mongoose": "database",
    "sequelize": "database", "typeorm": "database", "knex": "database", "@prisma/client": "database",
    "redis": "cache", "ioredis": "cache", "bull": "queue", "bullmq": "queue", "kafkajs": "queue", "amqplib": "queue",
    "aws-sdk": "cloud", "@aws-sdk": "cloud", "@google-cloud": "cloud", "firebase-admin": "cloud", "stripe": "payments",
    "openai": "llm", "@anthropic-ai/sdk": "llm", "@google/genai": "llm", "langchain": "llm",
}
_JVM_IO: dict[str, str] = {
    "java.net": "http", "okhttp3": "http", "org.apache.http": "http", "org.apache.hc": "http",
    "org.springframework.web.client": "http", "org.springframework.web.reactive.function.client": "http",
    "retrofit2": "http", "io.ktor.client": "http", "sttp": "http", "akka.http": "http",
    "java.sql": "database", "javax.sql": "database", "javax.persistence": "database", "jakarta.persistence": "database",
    "org.hibernate": "database", "org.springframework.jdbc": "database", "org.springframework.data": "database",
    "androidx.room": "database", "org.jetbrains.exposed": "database", "slick": "database", "doobie": "database",
    "com.mongodb": "database", "redis.clients": "cache", "org.apache.kafka": "queue", "org.springframework.kafka": "queue",
    "com.rabbitmq": "queue", "javax.mail": "messaging", "jakarta.mail": "messaging",
    "com.amazonaws": "cloud", "software.amazon.awssdk": "cloud", "com.google.cloud": "cloud", "com.stripe": "payments",
}
_GO_IO: dict[str, str] = {
    "net/http": "http", "google.golang.org/grpc": "http", "github.com/go-resty/resty": "http", "net/smtp": "messaging",
    "database/sql": "database", "gorm.io/gorm": "database", "github.com/jackc/pgx": "database", "github.com/jmoiron/sqlx": "database",
    "go.mongodb.org/mongo-driver": "database", "github.com/redis/go-redis": "cache", "github.com/go-redis/redis": "cache",
    "github.com/segmentio/kafka-go": "queue", "github.com/rabbitmq/amqp091-go": "queue", "github.com/aws/aws-sdk-go": "cloud",
    "github.com/aws/aws-sdk-go-v2": "cloud", "cloud.google.com/go": "cloud", "github.com/stripe/stripe-go": "payments",
    "github.com/sashabaranov/go-openai": "llm", "github.com/openai/openai-go": "llm",
}
_RUST_IO: dict[str, str] = {
    "reqwest": "http", "hyper": "http", "ureq": "http", "tonic": "http", "sqlx": "database", "diesel": "database",
    "tokio_postgres": "database", "rusqlite": "database", "mongodb": "database", "redis": "cache", "rdkafka": "queue",
    "lapin": "queue", "lettre": "messaging", "aws_sdk_s3": "cloud", "async_openai": "llm",
}
_PHP_IO: dict[str, str] = {
    "GuzzleHttp": "http", "Symfony\\Contracts\\HttpClient": "http", "Illuminate\\Support\\Facades\\Http": "http",
    "Illuminate\\Support\\Facades\\DB": "database", "Doctrine\\DBAL": "database", "Doctrine\\ORM": "database",
    "Illuminate\\Support\\Facades\\Cache": "cache", "Predis": "cache", "Illuminate\\Support\\Facades\\Mail": "messaging",
    "PHPMailer": "messaging", "Aws": "cloud", "Stripe": "payments", "OpenAI": "llm",
}
_RUBY_IO: dict[str, str] = {
    "HTTParty": "http", "Faraday": "http", "RestClient": "http", "Net": "http", "Redis": "cache", "Sidekiq": "queue",
    "PG": "database", "Mysql2": "database", "Mongo": "database", "ActionMailer": "messaging", "Mail": "messaging",
    "Aws": "cloud", "Stripe": "payments", "OpenAI": "llm",
}
_CSHARP_IO: dict[str, str] = {
    "HttpClient": "http", "IHttpClientFactory": "http", "RestClient": "http", "SqlConnection": "database", "SqlCommand": "database",
    "DbContext": "database", "NpgsqlConnection": "database", "MongoClient": "database", "ConnectionMultiplexer": "cache",
    "IDistributedCache": "cache", "SmtpClient": "messaging", "ServiceBusClient": "queue", "BlobServiceClient": "cloud",
    "AmazonS3Client": "cloud", "OpenAIClient": "llm",
}
_SWIFT_IO: dict[str, str] = {
    "URLSession": "http", "AF": "http", "Alamofire": "http", "NSPersistentContainer": "database", "ModelContext": "database",
    "Firestore": "database", "GRDB": "database", "CKContainer": "cloud",
}
_C_IO: dict[str, str] = {
    "curl_easy_perform": "http", "curl_multi_perform": "http", "httplib": "http", "connect": "network", "sendto": "network",
    "recv": "network", "sqlite3_exec": "database", "sqlite3_step": "database", "mysql_query": "database", "PQexec": "database",
    "redisCommand": "cache",
}
IO: dict[str, dict[str, str]] = {
    "python": PYTHON_IO, "javascript": _JS_IO, "typescript": _JS_IO, "java": _JVM_IO, "kotlin": _JVM_IO, "scala": _JVM_IO,
    "go": _GO_IO, "rust": _RUST_IO, "php": _PHP_IO, "ruby": _RUBY_IO, "csharp": _CSHARP_IO, "swift": _SWIFT_IO, "c": _C_IO, "cpp": _C_IO,
}
BY_NAME = frozenset({"ruby", "csharp", "swift", "c", "cpp"})
SEPARATOR = {"javascript": "/", "typescript": "/", "go": "/", "rust": "::", "php": "\\"}
NOT_IO = ("google.protobuf", "java.net.URI", "java.net.URLEncoder", "java.net.URLDecoder")

# Libraries that read human text, documents or web pages. Imported path or name in code -> library.
_JVM_TEXT = {"org.jsoup", "org.apache.tika", "org.apache.pdfbox", "opennlp", "edu.stanford.nlp", "org.apache.lucene.analysis"}
TEXT: dict[str, set[str]] = {
    "python": {"bs4", "nltk", "spacy", "textblob", "pytesseract", "easyocr", "pdfplumber", "PyPDF2", "pypdf", "pdfminer", "fitz",
               "pymupdf", "docx", "langdetect", "email", "email_reply_parser", "readability", "trafilatura", "dateparser",
               "speech_recognition", "whisper", "transformers", "lxml.html"},
    "javascript": {"cheerio", "natural", "compromise", "franc", "tesseract.js", "pdf-parse", "pdfjs-dist", "mammoth", "mailparser",
                   "jsdom", "turndown", "chrono-node", "@mozilla/readability"},
    "java": _JVM_TEXT, "kotlin": _JVM_TEXT, "scala": _JVM_TEXT,
    "go": {"github.com/PuerkitoBio/goquery", "golang.org/x/net/html", "github.com/otiai10/gosseract", "net/mail", "github.com/ledongthuc/pdf"},
    "rust": {"scraper", "select", "tesseract", "whatlang", "mailparse", "pdf_extract"},
    "php": {"Symfony\\Component\\DomCrawler", "Smalot\\PdfParser", "thiagoalessio\\TesseractOCR", "ZBateson\\MailMimeParser"},
    "ruby": {"Nokogiri", "RTesseract", "PDF", "Mail", "Treat"},
    "csharp": {"HtmlDocument", "TesseractEngine", "PdfReader", "MimeMessage", "HtmlParser"},
    "swift": {"NLTagger", "NLTokenizer", "NLLanguageRecognizer", "VNRecognizeTextRequest", "SFSpeechRecognizer", "SwiftSoup", "PDFDocument"},
    "cpp": {"TessBaseAPI", "gumbo_parse"}, "c": {"TessBaseAPI", "gumbo_parse", "htmlReadMemory"},
}
TEXT["typescript"] = TEXT["javascript"]
