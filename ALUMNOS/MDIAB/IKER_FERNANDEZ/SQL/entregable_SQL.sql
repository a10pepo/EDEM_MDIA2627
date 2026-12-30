-- PRÁCTICA 1
CREATE DATABASE Entregable_SQL;

CREATE TABLE IF NOT EXISTS departamentos (
    id INTEGER GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    nombre VARCHAR NOT NULL
);

CREATE TABLE IF NOT EXISTS empleados (
    id INTEGER GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    nombre VARCHAR NOT NULL,
    email VARCHAR,
    salario NUMERIC,
    departamento_id INTEGER REFERENCES departamentos(id)
);

CREATE TABLE IF NOT EXISTS proyectos (
    id INTEGER GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    nombre VARCHAR NOT NULL,
    fecha_inicio DATE,
    departamento_id INTEGER REFERENCES departamentos(id)
);

INSERT INTO departamentos (nombre)
VALUES ('Ventas'),
       ('Tecnología'),
       ('Legal'),
       ('I+D');

INSERT INTO empleados (nombre, email, salario, departamento_id)
VALUES
    ('Ana', 'ana@empresa.com', 52000, 2),
    ('Luis', 'luis@empresa.com', 38000, 2),
    ('Marta', 'marta@empresa.com', 45000, 1),
    ('Pablo', 'pablo@empresa.com', 31000, 1),
    ('Sara', 'sara@empresa.com', 29000, NULL);

INSERT INTO proyectos (nombre, fecha_inicio, departamento_id)
VALUES
    ('Web nueva', '2026-09-01', 2),
    ('App móvil', '2026-11-15', 2),
    ('Campaña de verano', '2027-05-01', 1);

SELECT * FROM departamentos;
SELECT * FROM empleados;
SELECT * FROM proyectos;

SELECT *
FROM empleados AS e
WHERE e.departamento_id IS NULL;

SELECT e.nombre AS empleado, d.nombre AS departamento
FROM empleados AS e
JOIN departamentos AS d
    ON e.departamento_id = d.id;

SELECT e.nombre AS empleado, d.nombre AS departamento
FROM empleados AS e
LEFT JOIN departamentos AS d
    ON e.departamento_id = d.id;

SELECT e.nombre AS empleado, d.nombre AS departamento
FROM empleados e
INNER JOIN departamentos d
    ON d.id = e.departamento_id;

SELECT e.nombre AS empleado, d.nombre AS departamento
FROM empleados e
LEFT JOIN departamentos d
    ON d.id = e.departamento_id;

SELECT e.nombre AS empleado, d.nombre AS departamento
FROM empleados e
FULL JOIN departamentos d
    ON d.id = e.departamento_id;

SELECT e.nombre AS empleado, d.nombre AS departamento
FROM empleados e
FULL JOIN departamentos d
    ON d.id = e.departamento_id
WHERE e.id IS NULL OR d.id IS NULL;

-- PRÁCTICA 2

-- 1. Obtener los trabajadores con un salario inferior al promedio
SELECT e.nombre, e.salario
FROM empleados e
WHERE (SELECT AVG(salario) FROM empleados) > e.salario;

-- 2. Consultar quién tiene el salario más alto de la empresa
SELECT nombre, salario
FROM empleados
WHERE salario IN (
    SELECT MAX(salario)
    FROM empleados
);

-- 3. Mostrar los nombres de los trabajadores de Tecnología
SELECT e.nombre
FROM empleados e
WHERE e.departamento_id IN (
    SELECT d.id
    FROM departamentos d
    WHERE d.nombre = 'Tecnología'
);
