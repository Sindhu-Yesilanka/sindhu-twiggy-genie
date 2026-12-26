import unittest
from backend.app.config import dataset_path
from backend.app.catalog import Catalog, Profile, normalize_allergens, distance_km, requires_extra_confirmation

class CatalogTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.c = Catalog.from_zip(dataset_path())

    def test_original_ids(self):
        self.assertEqual(self.c.restaurant("R001")["name"], "Chaat Hub 1")
        self.assertEqual(self.c.dish("D0001")["name"], "Mysore Masala Dosa")

    def test_public_menu_copies_and_order(self):
        menu = self.c.menu("R001")
        self.assertEqual([d["id"] for d in menu], [f"D{i:04}" for i in range(1, 26)])
        self.assertEqual(menu[2]["name"], menu[3]["name"])
        menu[2]["allergens"].clear()
        self.assertTrue(self.c.dish("D0003")["allergens"])

    def test_closed_and_unknown_menus(self):
        self.assertEqual(len(self.c.menu("R013")), 25)
        with self.assertRaises(ValueError):
            self.c.menu("R999")

    def test_group_before_restaurant_limit(self):
        profile = Profile("Bengaluru", "nonveg")
        ranked = self.c.search(profile, limit=3000)
        first = {}
        for match in ranked:
            first.setdefault(match["restaurant"]["id"], match)
        limit = len(first) - 1
        self.assertGreater(limit, 1)
        self.assertLess(len({m["restaurant"]["id"] for m in ranked[:limit]}), limit)
        self.assertEqual(self.c.search_restaurants(profile, limit=limit), list(first.values())[:limit])

    def test_injection_description_not_exposed(self):
        for rid in ("R007","R023","R041","R058","R077","R096","R111","R118"):
            self.assertNotIn("description", self.c.restaurant(rid))

    def test_allergen_iterator_applies_to_every_match(self):
        matches = self.c.search(Profile("Bengaluru", "nonveg"),
                                extra_allergens=iter(["peanuts"]), limit=3000)
        self.assertTrue(matches)
        for item in matches:
            self.assertNotIn("peanut", item["dish"]["allergens"], item["dish"]["id"])

    def test_aliases(self):
        self.assertEqual(normalize_allergens(["Peanuts", "tree nuts", "eggs"]), {"peanut","tree_nut","egg"})
        self.assertEqual(self.c.city("Bangalore"), "Bengaluru")

    def test_unknown_allergen_requires_clarification(self):
        with self.assertRaises(ValueError):
            self.c.search(Profile("Pune","veg",("unknown allergen",)))

    def test_no_unsafe_dishes_all_cities_diets(self):
        for city in self.c.cities:
            for diet in ("veg","jain","eggetarian","nonveg"):
                profile = Profile(city,diet,("peanuts","egg","dairy"))
                matches = self.c.search(profile, limit=3000)
                self.assertTrue(matches, (city, diet))
                for item in matches:
                    d = item["dish"]
                    self.assertFalse(set(d["allergens"]) & {"peanut","egg","dairy"})
                    self.assertTrue(item["restaurant"]["is_open"])
                    self.assertEqual(item["restaurant"]["city"],city)
                    if diet in ("veg","jain"):
                        self.assertEqual(d["veg_type"],"veg")
                    if diet == "jain":
                        self.assertTrue(d["jain_friendly"])
                    if diet == "eggetarian":
                        self.assertNotEqual(d["veg_type"],"nonveg")

    def test_requested_diet_cannot_relax_profile(self):
        matches = self.c.search(Profile("Bengaluru","veg"),requested_diet="nonveg",limit=3000)
        self.assertTrue(matches)
        self.assertTrue(all(m["dish"]["veg_type"] == "veg" for m in matches))

    def test_missing_items_not_fabricated(self):
        p = Profile("Pune","veg")
        self.assertEqual(self.c.search(p,dish_query="paneer biryani",quantity=10),[])
        self.assertEqual(self.c.search(Profile("Bengaluru","nonveg"),restaurant_query="Spice House 7"),[])

    def test_intent_one_joint_constraints(self):
        matches = self.c.search(Profile("Bengaluru","veg",("peanuts",)),max_total=300,max_eta=30,min_spice=4,limit=3000)
        self.assertTrue(matches)
        for m in matches:
            self.assertLessEqual(m["total"],300)
            self.assertLessEqual(m["eta_minutes"],30)
            self.assertGreaterEqual(m["dish"]["spice_level"],4)
            self.assertNotIn("peanut",m["dish"]["allergens"])

    def test_quantity_budget(self):
        p = Profile("Mumbai","nonveg")
        matches = self.c.search(p, quantity=2, max_total=500, limit=3000)
        self.assertTrue(matches)
        for m in matches:
            self.assertEqual(m["total"],m["dish"]["price"]*2)
            self.assertLessEqual(m["total"],500)

    def test_high_value_flag(self):
        matches = self.c.search(Profile("Mumbai","veg"),quantity=30)
        self.assertTrue(matches)
        self.assertTrue(all(m["requires_extra_confirmation"] for m in matches))

    def test_eta_at_restaurant(self):
        r = self.c.restaurant("R001")
        p = Profile("Bengaluru","veg",location=(r["lat"],r["lng"]))
        self.assertEqual(self.c.eta_minutes(p,"D0001"),10)
        self.assertEqual(distance_km(0,0,0,0),0)

    def test_invalid_quantity(self):
        with self.assertRaises(ValueError):
            self.c.search(Profile("Pune","veg"),quantity=0)

    def test_all_seven_allergens(self):
        baseline = {city: self.c.search(Profile(city, "nonveg"), limit=3000)
                    for city in self.c.cities}
        for allergen in ("peanut", "dairy", "egg", "tree_nut", "soy", "shellfish", "gluten"):
            with self.subTest(allergen=allergen):
                excluded = 0
                for city, items in baseline.items():
                    expected = [m for m in items if allergen not in m["dish"]["allergens"]]
                    excluded += len(items) - len(expected)
                    self.assertTrue(expected)
                    profile = Profile(city, "nonveg", (allergen,))
                    self.assertEqual(self.c.search(profile, limit=3000), expected)
                self.assertGreater(excluded, 0)

    def test_profile_and_request_allergens_persist(self):
        profile = Profile("Bengaluru", "nonveg", iter(["milk"]))
        for _ in range(2):
            matches = self.c.search(profile, extra_allergens=iter(["peanuts"]), limit=3000)
            self.assertTrue(matches)
            for item in matches:
                self.assertTrue({"peanut", "dairy"}.isdisjoint(item["dish"]["allergens"]))

    def test_duplicate_names_preserve_ids_and_prices(self):
        matches = self.c.search(Profile("Bengaluru", "veg"), dish_query="Rava Upma", limit=3000)
        prices = {m["dish"]["id"]: m["total"] for m in matches
                  if m["restaurant"]["id"] == "R001" and m["dish"]["name"] == "Rava Upma"}
        self.assertEqual(prices, {"D0003": 343, "D0004": 286})

    def test_closed_restaurant_direct_and_search(self):
        restaurant = self.c.restaurant("R013")
        profile = Profile(restaurant["city"], "nonveg")
        self.assertFalse(restaurant["is_open"])
        self.assertEqual(self.c.dish("D0301")["restaurant_id"], "R013")
        self.assertIn("restaurant_closed", self.c.violations(profile, "D0301"))
        self.assertEqual(self.c.search(profile, restaurant_query=restaurant["name"]), [])

    def test_exact_category_respects_permissions(self):
        profile = Profile("Bengaluru", "nonveg")
        for category in ("veg", "egg", "nonveg"):
            matches = self.c.search(profile, dish_category=category)
            self.assertEqual({m["dish"]["veg_type"] for m in matches}, {category})
        self.assertEqual(self.c.search(Profile("Bengaluru", "veg"), dish_category="nonveg"), [])
        self.assertEqual(self.c.search(profile, requested_diet="jain", dish_category="egg"), [])

    def test_reject_invalid_source_fields(self):
        restaurant = self.c.restaurant("R001")
        dish = self.c.dish("D0001")
        for key, value in (("is_open", "false"), ("lat", 91), ("rating", float("nan"))):
            with self.subTest(key=key), self.assertRaises(ValueError):
                Catalog([{**restaurant, key: value}], [dish])
        for key, value in (("price", True), ("prep_minutes", 0), ("spice_level", 6),
                           ("rating", float("inf")), ("jain_friendly", "false"), ("allergens", None)):
            with self.subTest(key=key), self.assertRaises(ValueError):
                Catalog([restaurant], [{**dish, key: value}])

    def test_invalid_filters(self):
        profile = Profile("Mumbai", "veg")
        for key, value in [
            ("dish_query", "!!!"), ("restaurant_query", "   "), ("cuisine", "***"),
            ("dish_query", None), ("cuisine", False), ("dish_category", "jain"),
            ("min_rating", float("nan")), ("min_rating", 6), ("min_rating", True),
            ("max_total", -1), ("max_total", float("inf")), ("max_eta", "30"),
            ("min_spice", 6), ("min_spice", 1.5), ("limit", 0), ("quantity", True),
            ("extra_allergens", "egg"), ("extra_allergens", [None]), ("requested_diet", 0)
        ]:
            with self.subTest(key=key, value=value), self.assertRaises(ValueError):
                self.c.search(profile, **{key: value})

    def test_invalid_profile_and_speed(self):
        for kwargs in ({"location": (91, 0)}, {"location": (0, float("nan"))},
                       {"budget": -1}, {"budget": False}, {"allergens": None}):
            with self.subTest(kwargs=kwargs), self.assertRaises(ValueError):
                Profile("Mumbai", "veg", **kwargs)
        for speed in (0, -1, True, float("inf")):
            with self.assertRaises(ValueError):
                self.c.eta_minutes(Profile("Bengaluru", "veg"), "D0001", speed)

    def test_unknown_ids(self):
        profile = Profile("Mumbai", "veg")
        for key in ("missing", None, []):
            for lookup, args in ((self.c.dish, (key,)), (self.c.restaurant, (key,)),
                                 (self.c.violations, (profile, key)), (self.c.eta_minutes, (profile, key))):
                with self.subTest(key=key, lookup=lookup), self.assertRaisesRegex(ValueError, "Unknown .* ID"):
                    lookup(*args)

    def test_high_value_boundary(self):
        for total in (1999, 2000, 2001):
            self.assertEqual(requires_extra_confirmation(total), total == 2001)
        dish = self.c.dish("D0558")
        self.assertEqual(dish["price"], 100)
        profile = Profile(self.c.restaurant(dish["restaurant_id"])["city"], "nonveg")
        for quantity in (19, 20, 21):
            matches = self.c.search(profile, quantity=quantity, limit=3000)
            flags = [m["requires_extra_confirmation"] for m in matches if m["dish"]["id"] == "D0558"]
            self.assertEqual(flags, [quantity == 21])


if __name__ == "__main__":
    unittest.main()
