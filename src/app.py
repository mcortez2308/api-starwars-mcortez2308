"""
This module takes care of starting the API Server, Loading the DB and Adding the endpoints
"""
import os
import json
from urllib.request import Request, urlopen
from flask import Flask, request, jsonify, url_for
from flask_migrate import Migrate
from flask_swagger import swagger
from flask_cors import CORS
from utils import APIException, generate_sitemap
from admin import setup_admin
from models import db, User, People, Planet, Favorite

app = Flask(__name__)
app.url_map.strict_slashes = False

db_url = os.getenv("DATABASE_URL")
if db_url is not None:
    app.config['SQLALCHEMY_DATABASE_URI'] = db_url.replace(
        "postgres://", "postgresql://")
else:
    app.config['SQLALCHEMY_DATABASE_URI'] = "sqlite:////tmp/test.db"
app.config['SQLALCHEMY_TRACK_MODIFICATIONS'] = False

MIGRATE = Migrate(app, db)
db.init_app(app)
CORS(app)
setup_admin(app)

# Handle/serialize errors like a JSON object


@app.errorhandler(APIException)
def handle_invalid_usage(error):
    return jsonify(error.to_dict()), error.status_code

# generate sitemap with all your endpoints


@app.route('/')
def sitemap():
    return generate_sitemap(app)


@app.route('/user', methods=['GET'])
def handle_hello():

    response_body = {
        "msg": "Hello, this is your GET /user response "
    }

    return jsonify(response_body), 200


def get_current_user():
    user_id = request.headers.get("X-User-Id")
    if user_id is None:
        user = User.query.order_by(User.id).first()
        if user is None:
            raise APIException(
                "No users found. Create a user first.", status_code=404)
        return user

    try:
        user_id = int(user_id)
    except ValueError as exc:
        raise APIException("X-User-Id must be an integer",
                           status_code=400) from exc

    user = User.query.get(user_id)
    if user is None:
        raise APIException(
            f"User with id={user_id} was not found", status_code=404)
    return user


def fetch_swapi_json(url):
    request_obj = Request(url, headers={"User-Agent": "starwars-blog-api"})
    try:
        with urlopen(request_obj, timeout=20) as response:
            return json.loads(response.read().decode("utf-8"))
    except Exception as exc:
        raise APIException(
            f"Error calling SWAPI resource: {url}", status_code=502
        ) from exc


def sync_swapi_resource(resource_name, model_class, field_mapping):
    next_url = f"https://www.swapi.tech/api/{resource_name}?page=1&limit=10"
    created = 0
    updated = 0
    skipped = 0

    while next_url:
        page_payload = fetch_swapi_json(next_url)
        results = page_payload.get("results", [])
        next_url = page_payload.get("next")

        for item in results:
            detail_url = item.get("url")
            if not detail_url:
                skipped += 1
                continue

            detail_payload = fetch_swapi_json(detail_url)
            detail_result = detail_payload.get("result") or {}
            properties = detail_result.get("properties") or {}
            uid = detail_result.get("uid") or item.get("uid")

            if not uid:
                skipped += 1
                continue

            entity = model_class.query.filter_by(swapi_uid=str(uid)).first()
            is_new = entity is None
            if is_new:
                entity = model_class(swapi_uid=str(uid), name=properties.get(
                    "name") or item.get("name") or "unknown")
                db.session.add(entity)

            entity.name = properties.get("name") or entity.name
            for model_field, swapi_field in field_mapping.items():
                setattr(entity, model_field, properties.get(swapi_field))

            if is_new:
                created += 1
            else:
                updated += 1

    return {
        "resource": resource_name,
        "created": created,
        "updated": updated,
        "skipped": skipped,
    }


@app.route('/people', methods=['GET'])
def get_people():
    people = People.query.order_by(People.id).all()
    return jsonify([person.serialize() for person in people]), 200


@app.route('/people/<int:people_id>', methods=['GET'])
def get_single_people(people_id):
    person = People.query.get(people_id)
    if person is None:
        raise APIException(
            f"People with id={people_id} was not found", status_code=404)
    return jsonify(person.serialize()), 200


@app.route('/planets', methods=['GET'])
def get_planets():
    planets = Planet.query.order_by(Planet.id).all()
    return jsonify([planet.serialize() for planet in planets]), 200


@app.route('/planets/<int:planet_id>', methods=['GET'])
def get_single_planet(planet_id):
    planet = Planet.query.get(planet_id)
    if planet is None:
        raise APIException(
            f"Planet with id={planet_id} was not found", status_code=404)
    return jsonify(planet.serialize()), 200


@app.route('/users', methods=['GET'])
def get_users():
    users = User.query.order_by(User.id).all()
    return jsonify([user.serialize() for user in users]), 200


@app.route('/users/favorites', methods=['GET'])
def get_user_favorites():
    user = get_current_user()
    favorites = Favorite.query.filter_by(
        user_id=user.id).order_by(Favorite.id).all()
    return jsonify([favorite.serialize() for favorite in favorites]), 200


@app.route('/favorite/planet/<int:planet_id>', methods=['POST'])
def add_planet_favorite(planet_id):
    user = get_current_user()
    planet = Planet.query.get(planet_id)
    if planet is None:
        raise APIException(
            f"Planet with id={planet_id} was not found", status_code=404)

    existing = Favorite.query.filter_by(
        user_id=user.id, planet_id=planet_id).first()
    if existing is not None:
        return jsonify(existing.serialize()), 200

    favorite = Favorite(user_id=user.id, planet_id=planet_id)
    db.session.add(favorite)
    db.session.commit()
    return jsonify(favorite.serialize()), 201


@app.route('/favorite/people/<int:people_id>', methods=['POST'])
def add_people_favorite(people_id):
    user = get_current_user()
    people = People.query.get(people_id)
    if people is None:
        raise APIException(
            f"People with id={people_id} was not found", status_code=404)

    existing = Favorite.query.filter_by(
        user_id=user.id, people_id=people_id).first()
    if existing is not None:
        return jsonify(existing.serialize()), 200

    favorite = Favorite(user_id=user.id, people_id=people_id)
    db.session.add(favorite)
    db.session.commit()
    return jsonify(favorite.serialize()), 201


@app.route('/favorite/planet/<int:planet_id>', methods=['DELETE'])
def delete_planet_favorite(planet_id):
    user = get_current_user()
    favorite = Favorite.query.filter_by(
        user_id=user.id, planet_id=planet_id).first()
    if favorite is None:
        raise APIException(
            f"Planet favorite with id={planet_id} was not found for current user",
            status_code=404,
        )

    db.session.delete(favorite)
    db.session.commit()
    return jsonify({"done": True}), 200


@app.route('/favorite/people/<int:people_id>', methods=['DELETE'])
def delete_people_favorite(people_id):
    user = get_current_user()
    favorite = Favorite.query.filter_by(
        user_id=user.id, people_id=people_id).first()
    if favorite is None:
        raise APIException(
            f"People favorite with id={people_id} was not found for current user",
            status_code=404,
        )

    db.session.delete(favorite)
    db.session.commit()
    return jsonify({"done": True}), 200


@app.route('/sync/swapi', methods=['POST'])
def sync_swapi_data():
    people_summary = sync_swapi_resource(
        resource_name="people",
        model_class=People,
        field_mapping={
            "gender": "gender",
            "hair_color": "hair_color",
            "skin_color": "skin_color",
            "eye_color": "eye_color",
            "birth_year": "birth_year",
            "height": "height",
            "mass": "mass",
        },
    )

    planets_summary = sync_swapi_resource(
        resource_name="planets",
        model_class=Planet,
        field_mapping={
            "climate": "climate",
            "terrain": "terrain",
            "population": "population",
            "diameter": "diameter",
            "rotation_period": "rotation_period",
            "orbital_period": "orbital_period",
        },
    )

    db.session.commit()

    return jsonify({
        "done": True,
        "people": people_summary,
        "planets": planets_summary,
    }), 200


# this only runs if `$ python src/app.py` is executed
if __name__ == '__main__':
    PORT = int(os.environ.get('PORT', 3000))
    app.run(host='0.0.0.0', port=PORT, debug=False)
