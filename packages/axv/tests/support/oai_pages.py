from support.boundary import unprepared

from axv.common.web import Reply

FIRST = '<version version="v1"><date>Tue, 02 Jun 2026 17:30:00 GMT</date><size>12kb</size></version>'
SECOND = '<version version="v2"><date>Mon, 14 Dec 2026 09:00:00 GMT</date><size>13kb</size></version>'


DEFAULTS = {"identifier": "2606.01234", "datestamp": "2026-12-15", "versions": FIRST + SECOND, "categories": "math.OC cs.LG", "more": "", "title": "A Title"}


def record(identifier=None, **changes):
    return RECORD.format_map(DEFAULTS | changes | ({"identifier": identifier} if identifier else {}))


RECORD = """
        <record>
          <header><identifier>oai:arXiv.org:{identifier}</identifier><datestamp>{datestamp}</datestamp><setSpec>cs:cs:LG</setSpec></header>
          <metadata>
            <arXivRaw xmlns="http://arxiv.org/OAI/arXivRaw/">
              <id>{identifier}</id><submitter>Ada Lovelace</submitter>{versions}
              <title>{title}</title><authors>Ada Lovelace, Alan Turing</authors><categories>{categories}</categories>{more}
              <license>http://creativecommons.org/licenses/by/4.0/</license>
              <abstract>We don&#39;t assume x &lt; y.
  Second paragraph
continues here.</abstract>
            </arXivRaw>
          </metadata>
        </record>"""


def page(*records, following="<resumptionToken/>", error=""):
    listed = f"<ListRecords>{''.join(records)}{following}</ListRecords>" if records or following else ""
    document = f"""<?xml version="1.0" encoding="UTF-8"?>
        <OAI-PMH xmlns="http://www.openarchives.org/OAI/2.0/">
          <responseDate>2026-12-15T05:00:05Z</responseDate><request verb="ListRecords">http://oaipmh.arxiv.org/oai</request>
          {error}{listed}
        </OAI-PMH>"""
    return document.encode()


class Oai:
    def __init__(self, responses):
        self.waiting = list(responses)
        self.requests = []
        self.allowed = {}

    def fetch(self, url, seconds):
        self.requests.append(url)
        self.allowed[url] = seconds
        if not self.waiting:
            raise unprepared(f"arXiv was asked for {url} after every prepared answer was used")
        answer = self.waiting.pop(0)
        return answer if isinstance(answer, Reply) else Reply(url, 200, answer)
