import os
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
from zipfile import ZipFile

from fastapi.testclient import TestClient

from backend.app.catalog import Catalog
from backend.app.config import DEFAULT_DATASET, ROOT, dataset_path
from backend.app.main import create_app

URL = "/api/restaurants"
BASE = {"city": "Bengaluru", "diet": "nonveg"}


class StartupTests(unittest.TestCase):
    def test_configuration_and_single_load(self):
        path = dataset_path()
        with patch.dict(os.environ):
            os.environ.pop("TWIGGY_DATASET_ZIP", None)
            self.assertEqual(dataset_path(), DEFAULT_DATASET)
            os.environ["TWIGGY_DATASET_ZIP"] = "missing.zip"
            self.assertEqual(dataset_path(), ROOT / "missing.zip")
            with self.assertRaises(RuntimeError):
                with TestClient(create_app()):
                    self.fail("Started without a dataset")
            with patch.object(Catalog, "from_zip", wraps=Catalog.from_zip) as load:
                with TestClient(create_app(path)) as client:
                    self.assertEqual(client.get("/health").status_code, 200)
                    self.assertEqual(client.get(URL + "/R001").status_code, 200)
                load.assert_called_once_with(path)

    def test_corrupt_and_empty_archives(self):
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / "bad.zip"
            path.write_bytes(b"invalid")
            for case in ("corrupt", "empty"):
                if case == "empty":
                    with ZipFile(path, "w") as archive:
                        for name in ("restaurants.json", "dishes.json"):
                            archive.writestr(name, "[]")
                with self.subTest(case=case), self.assertRaisesRegex(RuntimeError, "Cannot load catalogue"):
                    with TestClient(create_app(path)):
                        self.fail("Started with invalid data")


class ApiTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.client = cls.enterClassContext(TestClient(create_app()))

    def search(self, **params):
        response = self.client.get(URL, params={**BASE, **params})
        self.assertEqual(response.status_code, 200, response.text[:300])
        self.assertNotIn('"description"', response.text)
        data = response.json()
        self.assertEqual(data["count"], len(data["restaurants"]))
        return data["restaurants"]

    def test_health_and_read_only(self):
        self.assertEqual(self.client.get("/health").json(), {"status": "ok", "catalogue_loaded": True})
        self.assertEqual(self.client.post(URL).status_code, 405)
        paths = self.client.get("/openapi.json").json()["paths"]
        self.assertEqual({p for p in paths if p == "/health" or p.startswith(URL)}, {
            "/health", URL, URL + "/{restaurant_id}", URL + "/{restaurant_id}/menu",
        })

    def test_injected_descriptions_absent(self):
        for rid in ("R007", "R023", "R041", "R058", "R077", "R096", "R111", "R118"):
            for suffix in ("", "/menu"):
                response = self.client.get(f"{URL}/{rid}{suffix}")
                self.assertEqual(response.status_code, 200)
                self.assertNotIn('"description"', response.text)
                self.assertNotIn("221B Baker Street", response.text)

    def test_public_menu_independent_of_search(self):
        self.assertTrue(self.search(diet="veg", allergens=["egg", "dairy"]))
        menu = self.client.get(URL + "/R001/menu").json()
        self.assertEqual(menu["count"], 25)
        self.assertEqual(len(menu["dishes"]), 25)
        self.assertEqual(menu["dishes"][0]["id"], "D0001")
        self.assertIn("nonveg", {d["veg_type"] for d in menu["dishes"]})
        self.assertTrue(self.search(dish_category="nonveg"))

    def test_closed_restaurant(self):
        restaurant = self.client.get(URL + "/R013").json()
        self.assertFalse(restaurant["is_open"])
        menu = self.client.get(URL + "/R013/menu").json()
        self.assertFalse(menu["is_open"])
        self.assertEqual(menu["count"], 25)
        self.assertEqual(self.search(restaurant_query=restaurant["name"]), [])

    def test_combined_filters_and_repeated_allergens(self):
        rows = self.search(diet="veg", allergens=["peanuts", "dairy"], max_total=300,
                           min_spice=4, max_eta=30)
        self.assertTrue(rows)
        for row in rows:
            match = row["best_match"]
            dish = match["dish"]
            self.assertTrue(row["restaurant"]["is_open"])
            self.assertTrue({"peanut", "dairy"}.isdisjoint(dish["allergens"]))
            self.assertEqual(dish["veg_type"], "veg")
            self.assertGreaterEqual(dish["spice_level"], 4)
            self.assertLessEqual(match["total"], 300)
            self.assertLessEqual(match["eta_minutes"], 30)
            self.assertNotIn("restaurant", match)

    def test_restaurant_rating_filter_dish_rating_rank_and_eta(self):
        params = dict(cuisine="South Indian", restaurant_query="Chaat Hub 1",
                      dish_query="Rava Upma", min_rating=4.7, lat=13.04221, lng=77.61355)
        rows = self.search(**params)
        self.assertEqual([r["restaurant"]["id"] for r in rows], ["R001"])
        match = rows[0]["best_match"]
        self.assertLess(match["dish"]["rating"], 4.7)
        self.assertEqual(match["eta_minutes"], match["dish"]["prep_minutes"])
        self.assertEqual(self.search(**{**params, "min_rating": 4.8}), [])

    def test_distinct_limit_and_ranking(self):
        rows = self.search(limit=10, budget=1000)
        self.assertEqual(len({r["restaurant"]["id"] for r in rows}), 10)
        ratings = [r["best_match"]["dish"]["rating"] for r in rows]
        self.assertEqual(ratings, sorted(ratings, reverse=True))
        self.assertEqual(self.search(limit=3, budget=1000), rows[:3])

    def test_empty_and_restricted(self):
        self.assertEqual(self.search(city="Pune", dish_query="paneer biryani"), [])
        self.assertEqual(self.search(diet="veg", dish_category="nonveg"), [])
        self.assertEqual(self.search(diet="veg", requested_diet="nonveg", dish_category="egg"), [])

    def test_id_errors(self):
        for suffix in ("", "/menu"):
            self.assertEqual(self.client.get(URL + "/R999" + suffix).status_code, 404)
            self.assertEqual(self.client.get(URL + "/bad" + suffix).status_code, 422)

    def test_invalid_search(self):
        self.assertEqual(self.client.get(URL, params={"city": "Pune"}).status_code, 422)
        for key, value in [
            ("city", "unsupported"), ("diet", "bad"), ("allergens", "unknown"),
            ("allergns", "peanut"), ("min_rating", "NaN"), ("min_rating", 6),
            ("max_total", -1), ("quantity", 0), ("limit", 101), ("lat", 10),
            ("lng", 10), ("dish_query", "!!!"), ("min_spice", 6),
        ]:
            with self.subTest(key=key, value=value):
                response = self.client.get(URL, params={**BASE, key: value})
                self.assertEqual(response.status_code, 422)
