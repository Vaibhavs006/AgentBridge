const pg = require("pg");
const { Queue: Q } = require("bullmq");

function round(x) { return Math.round(x); }

exports.executeQuery = function (sql) {
  switch (sql.kind) {
    case "a": return pg.query(sql);
    case "b": return new Q("x");
    default: return null;
  }
};

module.exports.round = round;
