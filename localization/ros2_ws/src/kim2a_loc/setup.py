from glob import glob

from setuptools import setup

package_name = "kim2a_loc"

setup(
    name=package_name,
    version="0.1.0",
    packages=[package_name],
    data_files=[
        ("share/ament_index/resource_index/packages", ["resource/" + package_name]),
        ("share/" + package_name, ["package.xml"]),
        ("share/" + package_name + "/launch", glob("launch/*.launch.py")),
        ("share/" + package_name + "/config", glob("config/*.yaml")),
    ],
    install_requires=["setuptools"],
    zip_safe=True,
    maintainer="Jo'el Evander",
    description="Map sidecar of the semi-trackless AGV KIM2A",
    license="Proprietary",
    entry_points={
        "console_scripts": [
            "bridge_node = kim2a_loc.bridge_node:main",
            "wit_imu_node = kim2a_loc.wit_imu_node:main",
            "lrm020_node = kim2a_loc.lrm020_node:main",
        ],
    },
)
