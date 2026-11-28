"""Parsing helpers of the smaller sources (religion, transport, health, KNMI, wonders, NLOG, RVO energy)."""

import ssl
import unittest
import urllib.error

from pipeline.core import fetch
from pipeline.sources.cbs_transport import classify_flows
from pipeline.sources.knmi_hazards import event_kind, foreign_country
from pipeline.sources.nl_wonders import polygon_centroid, slug, wo_enrolment
from pipeline.sources.nlog_subsurface import to_year
from pipeline.sources.rivm_health import regional_rows
from pipeline.sources.rvo_energy import renewables_by_region


class TransportTests(unittest.TestCase):
    def test_total_flow_is_not_mistaken_for_outbound(self):
        flows = [
            {"Key": "A1 ", "Title": "Totaal aan- en afvoer"},
            {"Key": "A2", "Title": "Aanvoer naar Nederland"},
            {"Key": "A3", "Title": "Afvoer naar buitenland"},
        ]
        self.assertEqual(classify_flows(flows), ("A1", "A2", "A3"))


class KnmiTests(unittest.TestCase):
    def test_event_kind(self):
        self.assertEqual(event_kind("induced or triggered event"), "induced")
        self.assertEqual(event_kind("quarry blast"), "blast")
        self.assertEqual(event_kind("earthquake"), "tectonic")

    def test_foreign_country(self):
        self.assertEqual(foreign_country("Bottrop (Duitsland)"), "DE")
        self.assertEqual(foreign_country("Mons (België)"), "BE")
        self.assertIsNone(foreign_country("Huizinge"))
        self.assertIsNone(foreign_country("nabij Delfzijl"))


class WondersTests(unittest.TestCase):
    def test_wo_enrolment_sums_rows_per_institution_and_year(self):
        rows = [
            {"STUDIEJAAR": "2024", "INSTELLINGSCODE_ACTUEEL": "21PB", "AANTAL_INGESCHREVENEN": "10"},
            {"STUDIEJAAR": "2024", "INSTELLINGSCODE_ACTUEEL": "21PB", "AANTAL_INGESCHREVENEN": "5"},
            {"STUDIEJAAR": "2025", "INSTELLINGSCODE_ACTUEEL": "21PB", "AANTAL_INGESCHREVENEN": "7"},
            {"STUDIEJAAR": "2025", "INSTELLINGSCODE_ACTUEEL": "", "AANTAL_INGESCHREVENEN": "7"},
            {"STUDIEJAAR": "x", "INSTELLINGSCODE_ACTUEEL": "21PC", "AANTAL_INGESCHREVENEN": "7"},
        ]
        self.assertEqual(wo_enrolment(rows), {"21PB": {2024: 15, 2025: 7}})

    def test_polygon_centroid_subtracts_holes(self):
        square = [[0, 0], [4, 0], [4, 4], [0, 4], [0, 0]]
        hole = [[0, 0], [2, 0], [2, 2], [0, 2], [0, 0]]  # lower-left quarter removed
        lon, lat = polygon_centroid({"type": "Polygon", "coordinates": [square, hole]})
        self.assertAlmostEqual(lon, 28 / 12, places=6)  # (16 * 2 - 4 * 1) / (16 - 4)
        self.assertAlmostEqual(lat, lon, places=6)
        self.assertEqual(polygon_centroid({"type": "Point", "coordinates": [1, 2]}), None)

    def test_slug(self):
        self.assertEqual(slug("Grenspark De Zoom - Kalmthoutse Heide"), "grenspark-de-zoom-kalmthoutse-heide")


class NlogTests(unittest.TestCase):
    def test_to_year(self):
        self.assertEqual(to_year("1976"), 1976)
        self.assertIsNone(to_year(None))
        self.assertIsNone(to_year(""))
        self.assertIsNone(to_year("n/a"))


class HealthTests(unittest.TestCase):
    def test_regional_rows_strips_codes_and_filters_prefix(self):
        rows = [
            {"RegioS": "GM0014", "a": 1.5},
            {"RegioS": "PV20  ", "a": 2.0},
            {"RegioS": "NL01  ", "a": 3.0},
            {"RegioS": "GM0088", "a": None},
        ]
        self.assertEqual(regional_rows(rows, {"x": "a"}, "GM"), {"GM0014": {"x": 1.5}, "GM0088": {"x": None}})
        self.assertEqual(regional_rows(rows, {"x": "a"}, "NL"), {"NL01": {"x": 3.0}})


class RenewablesTests(unittest.TestCase):
    def test_groups_by_year_region_and_source(self):
        rows = [
            {"RegioS": "NL01  ", "BronEnTechniek": "E006637 ", "Perioden": "2025JJ00",
             "OpgesteldElektrischVermogen_1": 7017, "NietGenormaliseerdeProductie_2": 16966, "GenormaliseerdeProductie_3": 17446},
            {"RegioS": "PV99  ", "BronEnTechniek": "E006637 ", "Perioden": "2025JJ00", "OpgesteldElektrischVermogen_1": 1},
            {"RegioS": "ES01  ", "BronEnTechniek": "E006637 ", "Perioden": "2025JJ00", "OpgesteldElektrischVermogen_1": 1},
            {"RegioS": "PV20  ", "BronEnTechniek": "UNKNOWN", "Perioden": "2025JJ00", "OpgesteldElektrischVermogen_1": 1},
        ]
        out = renewables_by_region(rows)["years"]
        self.assertEqual(list(out), ["2025"])
        self.assertEqual(list(out["2025"]), ["NL01"])
        self.assertEqual(out["2025"]["NL01"]["wind_onshore"], {"mw": 7017, "gwh": 16966, "gwh_normalised": 17446})


class FetchTlsTests(unittest.TestCase):
    def test_certificate_failures_are_not_retried(self):
        exc = urllib.error.URLError(ssl.SSLCertVerificationError("unable to get local issuer certificate"))
        self.assertFalse(fetch._retryable(exc))
        self.assertTrue(fetch._retryable(urllib.error.URLError(ConnectionResetError())))


if __name__ == "__main__":
    unittest.main()
